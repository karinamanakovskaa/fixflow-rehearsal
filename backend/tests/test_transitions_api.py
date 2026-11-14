"""Lifecycle transitions through the API (LIFE-01..08).

Every move is tried: each allowed (from, to) with each allowed role succeeds and writes
history + audit; each pair outside the table gives 409; each role outside the allowed
set gives 403; ownership, reasons and notes are enforced.
"""

import itertools

from sqlalchemy import select

from app.domain.lifecycle_rules import ALLOWED_TRANSITIONS
from app.models import Assignment, AuditEvent, RequestStatusHistory, ServiceRequest
from app.models.enums import RequestStatus, Role
from tests.factories import make_assignment
from tests.request_env import FINAL_NOTE, Env

STATUSES = [s.value for s in RequestStatus]

# The assignment that matches a request status (so the technician is "the assigned one").
ASSIGNMENT_FOR = {
    "SCHEDULED": "SCHEDULED",
    "ACCEPTED": "ACCEPTED",
    "IN_PROGRESS": "IN_PROGRESS",
    "BLOCKED": "BLOCKED",
    "COMPLETED": "COMPLETED",
    "CLOSED": "COMPLETED",
    "REOPENED": "COMPLETED",
}


def _prepared(env: Env, status: str) -> ServiceRequest:
    """A request of customer A in `status`, with technician A assigned where it fits."""
    req = env.request(status)
    make_assignment(
        env.db, req, env.tech_a, env.w.dispatcher_a, status=ASSIGNMENT_FOR.get(status, "SCHEDULED")
    )
    return req


def _status(env: Env, model: type[ServiceRequest] | type[Assignment], obj_id: object) -> str:
    env.db.expire_all()
    obj = env.db.get(model, obj_id)
    assert obj is not None
    return obj.status


def _headers_for(env: Env, role: str) -> dict[str, str]:
    return {
        Role.CUSTOMER: env.customer,
        Role.DISPATCHER: env.dispatcher,
        Role.ADMIN: env.admin,
        Role.TECHNICIAN: env.technician,
    }[Role(role)]


FULL_BODY = {"reason": "Reason given for the test", "note": "Resolution note for the test"}


def test_every_allowed_transition_succeeds_and_is_recorded(env: Env) -> None:
    failures = []
    attempts = 0
    for (from_status, to_status), roles in sorted(ALLOWED_TRANSITIONS.items()):
        if to_status == "SCHEDULED":
            continue  # done by the assignment endpoint (phase 4); see the test below
        for role in sorted(roles):
            attempts += 1
            req = _prepared(env, from_status)
            if to_status == "COMPLETED":
                env.work_photo(req.id)  # LIFE-05: a photo of the work is required
            resp = env.move(req.id, _headers_for(env, role), to_status, **FULL_BODY)
            if resp.status_code != 200 or resp.json()["status"] != to_status:
                failures.append((from_status, to_status, role, resp.status_code, resp.text))
                continue
            env.db.expire_all()
            history = env.db.scalars(
                select(RequestStatusHistory).where(
                    RequestStatusHistory.request_id == req.id,
                    RequestStatusHistory.from_status.is_not(None),
                )
            ).all()
            assert [(h.from_status, h.to_status) for h in history] == [(from_status, to_status)]
            assert history[0].reason == FULL_BODY["reason"]
            audit = env.db.scalars(
                select(AuditEvent).where(
                    AuditEvent.action == "request.transition",
                    AuditEvent.object_id == str(req.id),
                )
            ).all()
            assert len(audit) == 1
            assert audit[0].before is not None and audit[0].before["status"] == from_status
            assert audit[0].after is not None and audit[0].after["status"] == to_status
    assert attempts == 26  # 15 moves x their roles, minus TRIAGED->SCHEDULED (2 roles)
    assert failures == []


def test_every_transition_outside_the_table_is_409(env: Env) -> None:
    """All 85 pairs that are not in the table, tried by an admin (the broadest role)."""
    failures = []
    attempts = 0
    for from_status, to_status in itertools.product(STATUSES, STATUSES):
        if (from_status, to_status) in ALLOWED_TRANSITIONS:
            continue
        attempts += 1
        req = _prepared(env, from_status)
        resp = env.move(req.id, env.admin, to_status, **FULL_BODY)
        expected_code = (
            "USE_ASSIGNMENT_ENDPOINT" if to_status == "SCHEDULED" else "ILLEGAL_TRANSITION"
        )
        if resp.status_code != 409 or resp.json()["error"]["code"] != expected_code:
            failures.append((from_status, to_status, resp.status_code, resp.text))
        env.db.expire_all()
        assert _status(env, ServiceRequest, req.id) == from_status
    assert attempts == 85
    assert failures == []


def test_every_role_outside_the_allowed_set_is_403(env: Env) -> None:
    failures = []
    attempts = 0
    for (from_status, to_status), roles in sorted(ALLOWED_TRANSITIONS.items()):
        if to_status == "SCHEDULED":
            continue
        for role in sorted({r.value for r in Role} - roles):
            attempts += 1
            req = _prepared(env, from_status)
            resp = env.move(req.id, _headers_for(env, role), to_status, **FULL_BODY)
            if (
                resp.status_code != 403
                or resp.json()["error"]["code"] != "TRANSITION_FORBIDDEN_FOR_ROLE"
            ):
                failures.append((from_status, to_status, role, resp.status_code, resp.text))
    assert attempts == 30  # 14 moves x 4 roles - 26 allowed
    assert failures == []


def test_triaged_to_scheduled_requires_the_assignment_endpoint(env: Env) -> None:
    req = env.request("TRIAGED")
    resp = env.move(req.id, env.dispatcher, "SCHEDULED")
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "USE_ASSIGNMENT_ENDPOINT"


def test_final_statuses_accept_nothing(env: Env) -> None:
    for status in ("CLOSED", "CANCELED"):
        req = env.request(status)
        for target in STATUSES:
            resp = env.move(req.id, env.admin, target, **FULL_BODY)
            assert resp.status_code == 409, (status, target)


# --- ownership --------------------------------------------------------------------------


def test_only_the_assigned_technician_can_act(env: Env) -> None:
    req = env.request("SCHEDULED")
    make_assignment(env.db, req, env.tech2_a, env.w.dispatcher_a, status="SCHEDULED")
    # Technician A has no assignment on it: the request is invisible to them.
    resp = env.move(req.id, env.technician, "ACCEPTED")
    assert resp.status_code == 404
    # Technician 2 is the assignee.
    resp = env.move(req.id, env.h(env.technician2_a), "ACCEPTED")
    assert resp.status_code == 200, resp.text


def test_previous_technician_who_still_sees_the_request_gets_403(env: Env) -> None:
    """Technician A completed earlier work on the request (visible to them), but the
    current visit belongs to technician 2: A may not block it."""
    req = env.request("IN_PROGRESS")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="COMPLETED")
    make_assignment(env.db, req, env.tech2_a, env.w.dispatcher_a, status="IN_PROGRESS")
    resp = env.move(req.id, env.technician, "BLOCKED", reason="Waiting for spare part")
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "NOT_ASSIGNED_TECHNICIAN"
    # BLOCKED is set only by the assigned technician (product decision); staff get 403.
    resp = env.move(req.id, env.dispatcher, "BLOCKED", reason="Waiting for spare part")
    assert resp.status_code == 403


def test_customer_cannot_touch_another_customers_request(env: Env) -> None:
    req = env.request("SUBMITTED")
    resp = env.move(req.id, env.customer2, "CANCELED")
    assert resp.status_code == 404
    env.db.expire_all()
    assert _status(env, ServiceRequest, req.id) == "SUBMITTED"


def test_request_of_another_org_is_404(env: Env) -> None:
    req = env.request("SUBMITTED")
    resp = env.move(req.id, env.h(env.w.admin_b, env.w.org_b), "TRIAGED")
    assert resp.status_code == 404
    # The same user who is DISPATCHER in A but CUSTOMER in B, acting in org B.
    resp = env.move(req.id, env.h(env.w.multi, env.w.org_b), "CANCELED")
    assert resp.status_code == 404


# --- reasons and notes --------------------------------------------------------------------


def test_reason_required_for_every_role(env: Env) -> None:
    cases = [
        ("IN_PROGRESS", "BLOCKED", env.technician),
        ("COMPLETED", "REOPENED", env.customer),
        ("TRIAGED", "CANCELED", env.dispatcher),
        ("SCHEDULED", "CANCELED", env.admin),
    ]
    for from_status, to_status, hdrs in cases:
        req = _prepared(env, from_status)
        for body in ({}, {"reason": "   "}):
            resp = env.move(req.id, hdrs, to_status, **body)
            assert resp.status_code == 422, (from_status, to_status, resp.text)
            assert resp.json()["error"]["code"] == "REASON_REQUIRED"


def test_staff_need_a_reason_but_the_customer_does_not(env: Env) -> None:
    req = env.request("SUBMITTED")
    resp = env.move(req.id, env.dispatcher, "CANCELED")
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "REASON_REQUIRED"
    resp = env.move(req.id, env.customer, "CANCELED")
    assert resp.status_code == 200

    done = _prepared(env, "COMPLETED")
    assert env.move(done.id, env.admin, "CLOSED").status_code == 422
    assert env.move(done.id, env.customer, "CLOSED").status_code == 200


def test_unblocking_needs_a_resolution_note(env: Env) -> None:
    req = _prepared(env, "BLOCKED")
    resp = env.move(req.id, env.technician, "IN_PROGRESS")
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "NOTE_REQUIRED"
    resp = env.move(req.id, env.technician, "IN_PROGRESS", note="Spare part arrived")
    assert resp.status_code == 200
    env.db.expire_all()
    last = env.db.scalars(
        select(RequestStatusHistory)
        .where(RequestStatusHistory.request_id == req.id)
        .order_by(RequestStatusHistory.created_at.desc())
    ).first()
    assert last is not None and last.note == "Spare part arrived"


# --- side effects -----------------------------------------------------------------------


def test_decline_and_unassign_free_the_slot_and_keep_history(env: Env) -> None:
    declined = env.request("SCHEDULED")
    a1 = make_assignment(env.db, declined, env.tech_a, env.w.dispatcher_a, status="SCHEDULED")
    assert env.move(declined.id, env.technician, "TRIAGED").status_code == 200

    unassigned = env.request("ACCEPTED")
    a2 = make_assignment(env.db, unassigned, env.tech_a, env.w.dispatcher_a, status="ACCEPTED")
    resp = env.move(unassigned.id, env.dispatcher, "TRIAGED", reason="Customer asked to move")
    assert resp.status_code == 200
    assert resp.json()["current_assignment"] is None

    env.db.expire_all()
    first = env.db.get(Assignment, a1.id)
    second = env.db.get(Assignment, a2.id)
    assert first is not None and (first.status, first.is_active) == ("DECLINED", False)
    assert second is not None and (second.status, second.is_active) == ("UNASSIGNED", False)
    assert second.ended_reason == "Customer asked to move"


def test_assignment_follows_the_work(env: Env) -> None:
    req = env.request("SCHEDULED")
    a = make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="SCHEDULED")
    steps = [
        ("ACCEPTED", {}, "ACCEPTED"),
        ("IN_PROGRESS", {}, "IN_PROGRESS"),
        ("BLOCKED", {"reason": "No access to the roof"}, "BLOCKED"),
        ("IN_PROGRESS", {"note": "Got the key from security"}, "IN_PROGRESS"),
        ("COMPLETED", {"note": FINAL_NOTE}, "COMPLETED"),
    ]
    for to_status, body, assignment_status in steps:
        if to_status == "COMPLETED":
            env.work_photo(req.id)  # LIFE-05
        resp = env.move(req.id, env.technician, to_status, **body)
        assert resp.status_code == 200, resp.text
        env.db.expire_all()
        assert _status(env, Assignment, a.id) == assignment_status
    data = env.get(f"/requests/{req.id}", env.customer).json()
    assert data["status"] == "COMPLETED" and data["completed_at"] is not None


def test_expected_status_guards_against_stale_clients(env: Env) -> None:
    req = env.request("SUBMITTED")
    assert env.move(req.id, env.dispatcher, "TRIAGED").status_code == 200
    resp = env.move(req.id, env.admin, "CANCELED", reason="Duplicate", expected_status="SUBMITTED")
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "STATUS_CHANGED"
    assert resp.json()["error"]["details"]["current_status"] == "TRIAGED"


def test_unknown_status_value_is_422(env: Env) -> None:
    req = env.request("SUBMITTED")
    assert env.move(req.id, env.admin, "DONE").status_code == 422


# --- LIFE-05: final note --------------------------------------------------------------------


def test_completion_needs_a_final_note_of_20_characters(env: Env) -> None:
    req = env.request("IN_PROGRESS")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="IN_PROGRESS")
    data = env.get(f"/requests/{req.id}", env.technician).json()
    complete = next(a for a in data["allowed_actions"] if a["to_status"] == "COMPLETED")
    assert complete["note_required"] is True
    for note in (None, "Done", "x" * 19, "   " + "y" * 18 + "   "):
        resp = env.move(req.id, env.technician, "COMPLETED", note=note)
        assert resp.status_code == 422, note
        assert resp.json()["error"]["code"] == "COMPLETION_NOTE_REQUIRED"
    env.work_photo(req.id)  # LIFE-05: the photo rule is tested in test_completion_photo.py
    resp = env.move(req.id, env.technician, "COMPLETED", note="z" * 20)
    assert resp.status_code == 200, resp.text
    timeline = env.get(f"/requests/{req.id}", env.customer).json()["timeline"]
    done = [e for e in timeline if e["details"].get("to_status") == "COMPLETED"]
    assert done[0]["details"]["note"] == "z" * 20
