"""Shared idempotency service (API-03/04): stored in PostgreSQL, keyed by command id."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.main import app
from app.models import Assignment, IdempotencyKey, ServiceRequest
from app.services.idempotency import payload_hash
from tests.conftest import TEST_CLIENT_IP
from tests.request_env import API
from tests.sched_env import Sched


def _assignments(sched: Sched, req: ServiceRequest) -> int:
    sched.env.db.expire_all()
    return (
        sched.env.db.scalar(
            select(func.count()).select_from(Assignment).where(Assignment.request_id == req.id)
        )
        or 0
    )


def _with_key(hdrs: dict[str, str], key: str) -> dict[str, str]:
    return {**hdrs, "Idempotency-Key": key}


def test_payload_hash_ignores_key_order_and_uuid_form() -> None:
    some_id = uuid.uuid4()
    assert payload_hash({"a": 1, "b": some_id}) == payload_hash({"b": str(some_id), "a": 1})
    assert payload_hash({"a": 1}) != payload_hash({"a": 2})


def test_retried_assignment_with_the_same_key_returns_the_original_response(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    hdrs = _with_key(env.dispatcher, f"assign-{uuid.uuid4()}")
    first = sched.assign(req, env.tech_a, "11:00", "12:00", hdrs=hdrs)
    again = sched.assign(req, env.tech_a, "11:00", "12:00", hdrs=hdrs)
    assert (first.status_code, again.status_code) == (201, 201), again.text
    assert first.json() == again.json()
    assert _assignments(sched, req) == 1


def test_without_a_key_a_retry_is_refused_not_duplicated(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    again = sched.assign(req, env.tech_a, "11:00", "12:00")
    assert (again.status_code, again.json()["error"]["code"]) == (409, "ILLEGAL_TRANSITION")
    assert _assignments(sched, req) == 1


def test_same_key_with_another_payload_is_a_conflict(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    hdrs = _with_key(env.dispatcher, f"assign-{uuid.uuid4()}")
    assert sched.assign(req, env.tech_a, "11:00", "12:00", hdrs=hdrs).status_code == 201
    other = sched.assign(req, env.tech2_a, "11:00", "12:00", hdrs=hdrs)
    assert (other.status_code, other.json()["error"]["code"]) == (409, "IDEMPOTENCY_KEY_REUSED")
    assert _assignments(sched, req) == 1


def test_failed_command_is_not_remembered(sched: Sched) -> None:
    """Only successes are stored: after the cause of a 409 is fixed, the same command
    with the same key is executed for real."""
    env = sched.env
    req = env.request("SUBMITTED", title="Leaking tap in the kitchen")
    hdrs = _with_key(env.dispatcher, f"assign-{uuid.uuid4()}")
    refused = sched.assign(req, env.tech_a, "11:00", "12:00", hdrs=hdrs)
    assert refused.status_code == 409
    assert env.move(req.id, env.dispatcher, "TRIAGED").status_code == 200
    assert sched.assign(req, env.tech_a, "11:00", "12:00", hdrs=hdrs).status_code == 201


def test_key_survives_a_new_client_and_session(sched: Sched) -> None:
    """Protection lives in the database, not in the memory of one process (API-04)."""
    env = sched.env
    req = sched.triaged()
    key = f"assign-{uuid.uuid4()}"
    hdrs = _with_key(env.dispatcher, key)
    first = sched.assign(req, env.tech_a, "11:00", "12:00", hdrs=hdrs)
    assert first.status_code == 201
    start_at, end_at = sched.slot("11:00", "12:00")
    body = {"technician_id": str(env.tech_a.id), "start_at": start_at, "end_at": end_at}
    with TestClient(app, client=(TEST_CLIENT_IP, 50999)) as fresh:
        again = fresh.post(f"{API}/requests/{req.id}/assignment", headers=hdrs, json=body)
    assert again.status_code == 201 and again.json() == first.json()
    stored = env.db.scalar(select(IdempotencyKey).where(IdempotencyKey.key == key))
    assert stored is not None
    assert (stored.scope, stored.user_id) == ("assignment.create", env.w.dispatcher_a.id)


def test_reschedule_with_a_key_is_idempotent(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    start_at, end_at = sched.slot("14:00", "15:00")
    body = {
        "technician_id": str(env.tech_a.id),
        "start_at": start_at,
        "end_at": end_at,
        "reason": "Customer asked",
    }
    hdrs = _with_key(env.dispatcher, f"move-{uuid.uuid4()}")
    path = f"/requests/{req.id}/assignment/reschedule"
    first, again = env.post(path, hdrs, body), env.post(path, hdrs, body)
    assert (first.status_code, again.status_code) == (200, 200)
    assert first.json() == again.json()
    assert _assignments(sched, req) == 2  # the original visit (UNASSIGNED) + the new one


def test_invalid_key_header_is_rejected(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    resp = sched.assign(req, env.tech_a, "11:00", "12:00", hdrs=_with_key(env.dispatcher, "x"))
    assert resp.status_code == 422
    assert _assignments(sched, req) == 0
