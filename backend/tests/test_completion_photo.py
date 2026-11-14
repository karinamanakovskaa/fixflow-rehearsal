"""LIFE-05: completing a request needs a photo of the work from the current visit."""

import uuid
from typing import Any

from sqlalchemy import update

from app.models import ServiceRequest
from tests.factories import make_assignment
from tests.images import png
from tests.request_env import FINAL_NOTE, Env


def _in_progress(env: Env) -> ServiceRequest:
    req = env.request("IN_PROGRESS")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="IN_PROGRESS")
    return req


def _complete(env: Env, req: Any) -> Any:
    return env.move(req.id, env.technician, "COMPLETED", note=FINAL_NOTE)


def test_completion_without_a_photo_is_422(env: Env) -> None:
    req = _in_progress(env)
    data = env.get(f"/requests/{req.id}", env.technician).json()
    complete = next(a for a in data["allowed_actions"] if a["to_status"] == "COMPLETED")
    assert complete["photo_required"] is True
    resp = _complete(env, req)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "COMPLETION_PHOTO_REQUIRED"
    env.work_photo(req.id)
    assert _complete(env, req).status_code == 200


def test_customer_photo_does_not_count(env: Env) -> None:
    req = _in_progress(env)
    assert env.upload(req.id, env.customer, png(), kind="REQUEST").status_code == 201
    resp = _complete(env, req)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "COMPLETION_PHOTO_REQUIRED"


def test_photo_attached_to_the_technicians_note_counts(env: Env) -> None:
    req = _in_progress(env)
    file_id = env.upload(req.id, env.technician, png()).json()["id"]
    # An upload that no note claimed yet is not evidence.
    assert _complete(env, req).status_code == 422
    note = env.post(
        f"/requests/{req.id}/notes",
        env.technician,
        {
            "body": "Fixed, see the photo",
            "client_command_id": str(uuid.uuid4()),
            "attachment_ids": [file_id],
        },
    )
    assert note.status_code == 201
    assert _complete(env, req).status_code == 200


def test_photo_of_an_earlier_visit_does_not_count_after_rework(env: Env) -> None:
    req = _in_progress(env)
    env.work_photo(req.id)
    assert _complete(env, req).status_code == 200
    assert env.move(req.id, env.customer, "REOPENED", reason="Still leaking").status_code == 200
    assert env.move(req.id, env.dispatcher, "TRIAGED").status_code == 200
    # Second visit (inserted directly, like in the other lifecycle tests).
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="IN_PROGRESS")
    env.db.execute(
        update(ServiceRequest).where(ServiceRequest.id == req.id).values(status="IN_PROGRESS")
    )
    env.db.commit()
    resp = _complete(env, req)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "COMPLETION_PHOTO_REQUIRED"
    env.work_photo(req.id)
    assert _complete(env, req).status_code == 200


def _photo_flag(env: Env, req: Any) -> bool:
    data = env.get(f"/requests/{req.id}", env.technician).json()
    return data["current_assignment"]["has_completion_photo"]


def test_detail_reports_whether_the_completion_photo_exists(env: Env) -> None:
    """The mobile app checks the photo rule before sending COMPLETED; the flag must be the
    server's own verdict (customer photos and unclaimed note uploads do not count)."""
    req = _in_progress(env)
    assert _photo_flag(env, req) is False
    assert env.upload(req.id, env.customer, png(), kind="REQUEST").status_code == 201
    assert _photo_flag(env, req) is False
    assert env.upload(req.id, env.technician, png()).status_code == 201
    assert _photo_flag(env, req) is False
    env.work_photo(req.id)
    assert _photo_flag(env, req) is True
    assert _complete(env, req).status_code == 200
