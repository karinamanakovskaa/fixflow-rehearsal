"""Work notes: public/internal, immutable, idempotent (COMM-01/02, API-03/04)."""

import uuid
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.models import ServiceRequest, WorkNote
from tests.factories import make_assignment
from tests.request_env import Env


def _note(
    env: Env,
    req: ServiceRequest,
    hdrs: dict[str, str],
    body: str,
    visibility: str = "PUBLIC",
    command: str | None = None,
) -> Any:
    return env.post(
        f"/requests/{req.id}/notes",
        hdrs,
        {
            "body": body,
            "visibility": visibility,
            "client_command_id": command or str(uuid.uuid4()),
        },
    )


def _assigned(env: Env) -> ServiceRequest:
    req = env.request("IN_PROGRESS")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="IN_PROGRESS")
    return req


def _count(env: Env, req: ServiceRequest) -> int:
    return (
        env.db.scalar(
            select(func.count()).select_from(WorkNote).where(WorkNote.request_id == req.id)
        )
        or 0
    )


def test_customer_never_sees_internal_notes(env: Env) -> None:
    req = _assigned(env)
    assert _note(env, req, env.dispatcher, "Check the warranty", "INTERNAL").status_code == 201
    assert _note(env, req, env.technician, "Arriving at 11:00").status_code == 201
    assert _note(env, req, env.customer, "The gate code is 1234").status_code == 201

    staff = env.get(f"/requests/{req.id}/notes", env.dispatcher).json()
    assert [n["body"] for n in staff["items"]] == [
        "Check the warranty",
        "Arriving at 11:00",
        "The gate code is 1234",
    ]
    customer = env.get(f"/requests/{req.id}/notes", env.customer).json()
    assert [n["body"] for n in customer["items"]] == ["Arriving at 11:00", "The gate code is 1234"]
    assert customer["total"] == 2
    timeline = env.get(f"/requests/{req.id}", env.customer).json()["timeline"]
    assert all(e["details"].get("visibility") != "INTERNAL" for e in timeline)


def test_note_has_id_author_time_and_visibility(env: Env) -> None:
    req = _assigned(env)
    data = _note(env, req, env.technician, "Replaced the filter").json()
    assert data["id"] and data["created_at"]
    assert data["author_user_id"] == str(env.w.technician_a.id)
    assert data["author_name"] == env.w.technician_a.full_name
    assert (data["visibility"], data["kind"]) == ("PUBLIC", "NOTE")


def test_customer_cannot_write_internal_notes(env: Env) -> None:
    req = _assigned(env)
    resp = _note(env, req, env.customer, "Secret", "INTERNAL")
    assert (resp.status_code, resp.json()["error"]["code"]) == (403, "INTERNAL_NOTE_FORBIDDEN")
    assert _count(env, req) == 0


def test_only_people_who_see_the_request_can_write(env: Env) -> None:
    req = _assigned(env)
    assert _note(env, req, env.h(env.technician2_a), "Not my job").status_code == 404
    assert _note(env, req, env.customer2, "Not my request").status_code == 404
    other_org = env.h(env.w.admin_b, env.w.org_b)
    assert _note(env, req, other_org, "Other org").status_code == 404
    assert env.get(f"/requests/{req.id}/notes", other_org).status_code == 404
    assert _count(env, req) == 0


def test_no_notes_on_closed_or_canceled_requests(env: Env) -> None:
    for status in ("CLOSED", "CANCELED"):
        req = env.request(status)
        resp = _note(env, req, env.dispatcher, "Too late")
        assert (resp.status_code, resp.json()["error"]["code"]) == (409, "REQUEST_FINAL")


@pytest.mark.parametrize(
    "body",
    [
        {"body": "", "client_command_id": "00000000-0000-4000-8000-000000000001"},
        {"body": "   ", "client_command_id": "00000000-0000-4000-8000-000000000001"},
        {"body": "x" * 5001, "client_command_id": "00000000-0000-4000-8000-000000000001"},
        {"body": "No command id"},
        {"body": "Bad visibility", "visibility": "SECRET", "client_command_id": str(uuid.uuid4())},
    ],
)
def test_note_validation(env: Env, body: dict) -> None:
    req = _assigned(env)
    assert env.post(f"/requests/{req.id}/notes", env.dispatcher, body).status_code == 422


def test_retry_returns_the_same_note_and_other_content_conflicts(env: Env) -> None:
    req = _assigned(env)
    command = str(uuid.uuid4())
    first = _note(env, req, env.technician, "Replaced the filter", command=command)
    again = _note(env, req, env.technician, "Replaced the filter", command=command)
    assert (first.status_code, again.status_code) == (201, 201)
    assert first.json() == again.json()
    other = _note(env, req, env.technician, "Replaced the pump", command=command)
    assert (other.status_code, other.json()["error"]["code"]) == (409, "IDEMPOTENCY_KEY_REUSED")
    # Another user cannot take over the same command id either.
    stolen = _note(env, req, env.dispatcher, "Replaced the filter", command=command)
    assert (stolen.status_code, stolen.json()["error"]["code"]) == (409, "IDEMPOTENCY_KEY_REUSED")
    assert _count(env, req) == 1


def test_notes_cannot_be_edited_or_deleted(env: Env) -> None:
    req = _assigned(env)
    note = _note(env, req, env.technician, "Replaced the filter").json()
    url = f"/api/v1/requests/{req.id}/notes/{note['id']}"
    assert env.client.put(url, headers=env.dispatcher, json={"body": "x"}).status_code in (404, 405)
    assert env.client.delete(url, headers=env.dispatcher).status_code in (404, 405)
    # The database refuses it as well (trigger, migration 0005).
    with pytest.raises(DBAPIError):
        env.db.execute(
            text("UPDATE work_notes SET body = 'changed' WHERE id = :id"), {"id": note["id"]}
        )
    env.db.rollback()
    with pytest.raises(DBAPIError):
        env.db.execute(text("DELETE FROM work_notes WHERE id = :id"), {"id": note["id"]})
    env.db.rollback()
