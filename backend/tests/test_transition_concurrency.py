"""Concurrent transitions of one request (LIFE-08, SEC-07).

The source-state check is protected by a row lock in PostgreSQL (`SELECT ... FOR UPDATE`),
not by anything in process memory. Each worker uses its own HTTP client and therefore its
own database session/connection.
"""

import threading
import time
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text

from app.main import app
from app.models import RequestStatusHistory, ServiceRequest
from tests.conftest import TEST_CLIENT_IP
from tests.request_env import API, Env


def _history(env: Env, request_id: object) -> list[tuple[str | None, str]]:
    env.db.expire_all()
    rows = env.db.scalars(
        select(RequestStatusHistory)
        .where(RequestStatusHistory.request_id == request_id)
        .order_by(RequestStatusHistory.created_at)
    ).all()
    return [(h.from_status, h.to_status) for h in rows]


def test_same_transition_sent_in_parallel_succeeds_once(env: Env) -> None:
    req = env.request("SUBMITTED")
    staff = [env.dispatcher, env.admin] * 4  # 8 parallel attempts, two different users
    barrier = threading.Barrier(len(staff))

    def triage(hdrs: dict[str, str]) -> int:
        with TestClient(app, client=(TEST_CLIENT_IP, 50010)) as c:
            barrier.wait()
            return c.post(
                f"{API}/requests/{req.id}/transitions",
                headers=hdrs,
                json={"to_status": "TRIAGED"},
            ).status_code

    with ThreadPoolExecutor(max_workers=len(staff)) as pool:
        codes = sorted(pool.map(triage, staff))

    assert codes == [200] + [409] * (len(staff) - 1)
    assert _history(env, req.id) == [(None, "SUBMITTED"), ("SUBMITTED", "TRIAGED")]


def test_customer_cancel_and_dispatcher_triage_race_one_wins(env: Env) -> None:
    """Two different moves from SUBMITTED, each sent with `expected_status`."""
    req = env.request("SUBMITTED")
    jobs = [
        (env.customer, {"to_status": "CANCELED", "expected_status": "SUBMITTED"}),
        (env.dispatcher, {"to_status": "TRIAGED", "expected_status": "SUBMITTED"}),
    ]
    barrier = threading.Barrier(len(jobs))

    def run(job: tuple[dict[str, str], dict[str, str]]) -> int:
        hdrs, body = job
        with TestClient(app, client=(TEST_CLIENT_IP, 50011)) as c:
            barrier.wait()
            return c.post(
                f"{API}/requests/{req.id}/transitions", headers=hdrs, json=body
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(pool.map(run, jobs))

    assert codes == [200, 409]
    history = _history(env, req.id)
    assert len(history) == 2  # creation + exactly one transition
    env.db.expire_all()
    final = env.db.get(ServiceRequest, req.id)
    assert final is not None and final.status == history[-1][1]


def test_second_transition_waits_for_the_row_lock_and_rechecks(env: Env, db_engine: Engine) -> None:
    """Deterministic version: hold the row lock in a separate connection, start a
    transition, observe that it waits on the lock, then commit a status change; the
    waiting request must re-read the row and fail with 409."""
    req = env.request("SUBMITTED")
    headers = env.dispatcher

    with db_engine.connect() as holder:
        trans = holder.begin()
        holder.execute(
            text("SELECT id FROM service_requests WHERE id = :id FOR UPDATE"), {"id": req.id}
        )

        def triage() -> int:
            with TestClient(app, client=(TEST_CLIENT_IP, 50012)) as c:
                return c.post(
                    f"{API}/requests/{req.id}/transitions",
                    headers=headers,
                    json={"to_status": "TRIAGED"},
                ).status_code

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(triage)
            # Wait (bounded) until PostgreSQL reports a backend blocked on a lock.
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
            assert waiting >= 1
            assert not future.done()

            holder.execute(
                text("UPDATE service_requests SET status = 'CANCELED' WHERE id = :id"),
                {"id": req.id},
            )
            trans.commit()
            assert future.result(timeout=10) == 409

    env.db.expire_all()
    final = env.db.get(ServiceRequest, req.id)
    assert final is not None and final.status == "CANCELED"
