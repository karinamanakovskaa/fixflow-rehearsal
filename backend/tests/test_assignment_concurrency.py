"""Concurrent assignments (SCHED-04, SEC-07).

Each worker uses its own TestClient and therefore its own database session/connection.
The winner is decided by PostgreSQL: the request row lock for one request, and the
EXCLUDE constraint `ex_assignments_no_overlap` for one technician. Nothing in process
memory takes part in the decision.
"""

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text

from app.main import app
from app.models import Assignment, ServiceRequest, TechnicianProfile
from tests.conftest import TEST_CLIENT_IP
from tests.request_env import API
from tests.sched_env import Sched


def _post_in_parallel(jobs: list[tuple[str, dict[str, str], dict[str, str]]]) -> list[dict]:
    """POST every (path, headers, body) at the same moment from separate threads."""
    barrier = threading.Barrier(len(jobs))

    def run(index: int) -> dict:
        path, hdrs, body = jobs[index]
        with TestClient(app, client=(TEST_CLIENT_IP, 50100 + index)) as c:
            barrier.wait()
            resp = c.post(f"{API}{path}", headers=hdrs, json=body)
            return {"status": resp.status_code, "body": resp.json()}

    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        return list(pool.map(run, range(len(jobs))))


def _body(sched: Sched, tech: TechnicianProfile, start: str, end: str) -> dict[str, str]:
    start_at, end_at = sched.slot(start, end)
    return {"technician_id": str(tech.id), "start_at": start_at, "end_at": end_at}


def _active_visits(sched: Sched, tech: TechnicianProfile) -> int:
    sched.env.db.expire_all()
    return (
        sched.env.db.scalar(
            select(func.count())
            .select_from(Assignment)
            .where(Assignment.technician_id == tech.id, Assignment.is_active.is_(True))
        )
        or 0
    )


def test_two_overlapping_assignments_of_one_technician_exactly_one_wins(sched: Sched) -> None:
    env = sched.env
    first, second = sched.triaged("First leaking tap"), sched.triaged("Second leaking tap")
    results = _post_in_parallel(
        [
            (
                f"/requests/{first.id}/assignment",
                env.dispatcher,
                _body(sched, env.tech_a, "11:00", "12:00"),
            ),
            (
                f"/requests/{second.id}/assignment",
                env.admin,
                _body(sched, env.tech_a, "11:30", "12:30"),
            ),
        ]
    )
    codes = sorted(r["status"] for r in results)
    assert codes == [201, 409], results
    loser = next(r for r in results if r["status"] == 409)
    assert loser["body"]["error"]["code"] == "ASSIGNMENT_CONFLICT"
    assert _active_visits(sched, env.tech_a) == 1
    statuses = sorted(
        env.db.scalars(
            select(ServiceRequest.status).where(ServiceRequest.id.in_([first.id, second.id]))
        )
    )
    assert statuses == ["SCHEDULED", "TRIAGED"]


def test_many_parallel_attempts_on_one_slot_exactly_one_wins(sched: Sched) -> None:
    env = sched.env
    requests = [sched.triaged(f"Leaking tap number {i}") for i in range(6)]
    staff = [env.dispatcher, env.admin]
    results = _post_in_parallel(
        [
            (
                f"/requests/{r.id}/assignment",
                staff[i % 2],
                _body(sched, env.tech_a, "11:00", "12:00"),
            )
            for i, r in enumerate(requests)
        ]
    )
    assert sorted(r["status"] for r in results) == [201] + [409] * 5, results
    assert _active_visits(sched, env.tech_a) == 1


def test_one_request_assigned_twice_in_parallel_exactly_one_wins(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    results = _post_in_parallel(
        [
            (
                f"/requests/{req.id}/assignment",
                env.dispatcher,
                _body(sched, env.tech_a, "11:00", "12:00"),
            ),
            (
                f"/requests/{req.id}/assignment",
                env.admin,
                _body(sched, env.tech2_a, "14:00", "15:00"),
            ),
        ]
    )
    assert sorted(r["status"] for r in results) == [201, 409], results
    env.db.expire_all()
    active = env.db.scalars(
        select(Assignment).where(Assignment.request_id == req.id, Assignment.is_active.is_(True))
    ).all()
    assert len(active) == 1


def test_exclude_constraint_decides_when_the_precheck_cannot_see_the_rival(
    sched: Sched, db_engine: Engine
) -> None:
    """Deterministic version of the race: a rival transaction inserts an overlapping visit
    and holds it uncommitted. Our assignment passes the pre-check (the rival row is
    invisible), then its INSERT waits on the EXCLUDE constraint; once the rival commits,
    PostgreSQL rejects our row and the API answers 409 ASSIGNMENT_CONFLICT."""
    env = sched.env
    rival_req = env.request("SCHEDULED", title="Rival leaking tap")
    req = sched.triaged()
    body = _body(sched, env.tech_a, "11:00", "12:00")

    with db_engine.connect() as rival:
        trans = rival.begin()
        rival.execute(
            text(
                "INSERT INTO assignments (id, organization_id, request_id, technician_id, "
                "start_at, end_at, timezone, status, assigned_by_user_id) VALUES "
                "(gen_random_uuid(), :org, :req, :tech, :start, :end, 'Asia/Bishkek', "
                "'SCHEDULED', :user)"
            ),
            {
                "org": env.w.org_a.id,
                "req": rival_req.id,
                "tech": env.tech_a.id,
                "start": sched.at("11:30"),
                "end": sched.at("12:30"),
                "user": env.w.dispatcher_a.id,
            },
        )

        def assign() -> dict:
            with TestClient(app, client=(TEST_CLIENT_IP, 50200)) as c:
                resp = c.post(
                    f"{API}/requests/{req.id}/assignment", headers=env.dispatcher, json=body
                )
                return {"status": resp.status_code, "body": resp.json()}

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(assign)
            deadline = time.monotonic() + 10
            waiting = 0
            with db_engine.connect() as probe:
                while time.monotonic() < deadline:
                    waiting = probe.execute(
                        text(
                            "SELECT count(*) FROM pg_stat_activity "
                            "WHERE wait_event_type = 'Lock' AND datname = current_database()"
                        )
                    ).scalar_one()
                    if waiting:
                        break
                    time.sleep(0.05)
            assert waiting >= 1  # our INSERT is blocked by the rival's uncommitted row
            assert not future.done()
            trans.commit()
            result = future.result(timeout=10)

    assert result["status"] == 409, result
    assert result["body"]["error"]["code"] == "ASSIGNMENT_CONFLICT"
    assert result["body"]["error"]["details"] == {"constraint": "ex_assignments_no_overlap"}
    env.db.expire_all()
    fresh = env.db.get(ServiceRequest, req.id)
    assert fresh is not None and fresh.status == "TRIAGED"  # the whole command rolled back
    assert _active_visits(sched, env.tech_a) == 1
