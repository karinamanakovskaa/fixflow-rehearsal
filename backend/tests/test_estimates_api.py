"""Estimates: versions, immutability, customer decisions, work-start gate (EST-01..06)."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import AuditEvent, Estimate, ServiceRequest
from tests.factories import make_assignment
from tests.request_env import Env


def _body(minutes: int = 90, rate: int = 120000, lines: list[dict] | None = None) -> dict:
    if lines is None:
        lines = [{"description": "Copper pipe 15 mm", "quantity": 3, "unit_price_tyiyn": 2550}]
    return {"labor_minutes": minutes, "labor_rate_tyiyn_per_hour": rate, "lines": lines}


def _create(env: Env, req: ServiceRequest, **kw: Any) -> dict:
    resp = env.post(f"/requests/{req.id}/estimates", env.dispatcher, _body(**kw))
    assert resp.status_code == 201, resp.text
    return resp.json()


def _submit(env: Env, est: dict) -> dict:
    resp = env.post(f"/estimates/{est['id']}/submit", env.dispatcher, {})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _sent(env: Env, req: ServiceRequest, **kw: Any) -> dict:
    return _submit(env, _create(env, req, **kw))


def _code(resp: Any) -> str:
    return resp.json()["error"]["code"]


def _accepted(env: Env) -> ServiceRequest:
    """A request in ACCEPTED with the active assignment of technician A."""
    req = env.request("ACCEPTED")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="ACCEPTED")
    return req


def _offers_start(env: Env, req: ServiceRequest) -> bool:
    data = env.get(f"/requests/{req.id}", env.technician).json()
    return any(a["to_status"] == "IN_PROGRESS" for a in data["allowed_actions"])


# --- EST-01 / EST-05: content and totals -------------------------------------------------


def test_totals_are_integer_tyiyn_with_kgs_display(env: Env) -> None:
    req = env.request("TRIAGED")
    est = _create(env, req)
    assert (est["version"], est["status"]) == (1, "DRAFT")
    # 1.5 h x 1200 KGS/h = 1800 KGS; 3 x 25,50 KGS = 76,50 KGS
    assert est["labor_total_tyiyn"] == 180000
    assert est["materials_total_tyiyn"] == 7650
    assert est["total_tyiyn"] == 187650
    assert est["total_display"] == "1 876,50 KGS"
    assert est["currency"] == "KGS"
    [line] = est["lines"]
    assert (line["line_total_tyiyn"], line["line_total_display"]) == (7650, "76,50 KGS")


@pytest.mark.parametrize(
    "body",
    [
        _body(minutes=-1),
        _body(rate=-5),
        _body(lines=[{"description": "Pipe", "quantity": 0, "unit_price_tyiyn": 100}]),
        _body(lines=[{"description": "Pipe", "quantity": 1, "unit_price_tyiyn": -1}]),
        _body(lines=[{"description": "Pipe", "quantity": 1.5, "unit_price_tyiyn": 100}]),
        _body(lines=[{"description": "Pipe", "quantity": 1, "unit_price_tyiyn": 10.5}]),
    ],
)
def test_negative_or_fractional_values_are_rejected(env: Env, body: dict) -> None:
    req = env.request("TRIAGED")
    resp = env.post(f"/requests/{req.id}/estimates", env.dispatcher, body)
    assert resp.status_code == 422


def test_only_staff_create_estimates(env: Env) -> None:
    req = env.request("TRIAGED")
    assert env.post(f"/requests/{req.id}/estimates", env.customer, _body()).status_code == 403
    assert env.post(f"/requests/{req.id}/estimates", env.technician, _body()).status_code == 403
    assert env.post(f"/requests/{req.id}/estimates", env.admin, _body()).status_code == 201


def test_line_with_another_orgs_item_is_rejected(env: Env) -> None:
    item_b = env.post(
        "/inventory/items",
        env.h(env.w.admin_b, env.w.org_b),
        {"code": "B-1", "name": "Fuse", "unit": "pcs", "unit_price_tyiyn": 100},
    ).json()
    req = env.request("TRIAGED")
    line = {
        "inventory_item_id": item_b["id"],
        "description": "Fuse",
        "quantity": 1,
        "unit_price_tyiyn": 100,
    }
    resp = env.post(f"/requests/{req.id}/estimates", env.dispatcher, _body(lines=[line]))
    assert (resp.status_code, _code(resp)) == (404, "INVENTORY_ITEM_NOT_FOUND")


# --- EST-02 / EST-06: versions and immutability ---------------------------------------------


def test_one_draft_at_a_time_and_drafts_are_editable(env: Env) -> None:
    req = env.request("TRIAGED")
    est = _create(env, req)
    again = env.post(f"/requests/{req.id}/estimates", env.dispatcher, _body())
    assert (again.status_code, _code(again)) == (409, "DRAFT_EXISTS")
    edited = env.client.put(
        f"/api/v1/estimates/{est['id']}", headers=env.dispatcher, json=_body(minutes=60, lines=[])
    )
    assert edited.status_code == 200, edited.text
    assert (edited.json()["total_tyiyn"], edited.json()["lines"]) == (120000, [])


def test_submitted_estimate_cannot_be_changed(env: Env) -> None:
    req = env.request("TRIAGED")
    est = _sent(env, req)
    assert est["status"] == "AWAITING_APPROVAL" and est["submitted_at"] is not None
    resp = env.client.put(f"/api/v1/estimates/{est['id']}", headers=env.dispatcher, json=_body())
    assert (resp.status_code, _code(resp)) == (409, "ESTIMATE_IMMUTABLE")
    again = env.post(f"/estimates/{est['id']}/submit", env.dispatcher, {})
    assert (again.status_code, _code(again)) == (409, "ESTIMATE_NOT_DRAFT")


def test_database_rejects_changes_of_a_submitted_estimate(env: Env) -> None:
    """EST-02 also holds for code that bypasses the service (trigger, migration 0005)."""
    req = env.request("TRIAGED")
    est = _sent(env, req)
    with pytest.raises(IntegrityError):
        env.db.execute(
            text("UPDATE estimates SET labor_minutes = 1 WHERE id = :id"), {"id": est["id"]}
        )
    env.db.rollback()
    with pytest.raises(IntegrityError):
        env.db.execute(
            text("UPDATE estimate_lines SET quantity = 99 WHERE estimate_id = :id"),
            {"id": est["id"]},
        )
    env.db.rollback()
    with pytest.raises(IntegrityError):
        env.db.execute(text("DELETE FROM estimates WHERE id = :id"), {"id": est["id"]})
    env.db.rollback()
    with pytest.raises(IntegrityError):  # a decided version never goes back
        env.db.execute(
            text("UPDATE estimates SET status = 'DRAFT' WHERE id = :id"), {"id": est["id"]}
        )
    env.db.rollback()


def test_new_version_supersedes_the_old_one_when_submitted(env: Env) -> None:
    req = env.request("TRIAGED")
    v1 = _sent(env, req)
    v2 = _create(env, req, minutes=30)
    assert (v2["version"], v2["supersedes_id"]) == (2, v1["id"])
    # Until v2 is sent, v1 is still the one waiting for the customer.
    assert env.get(f"/estimates/{v1['id']}", env.customer).json()["status"] == "AWAITING_APPROVAL"
    v2 = _submit(env, v2)
    assert env.get(f"/estimates/{v1['id']}", env.customer).json()["status"] == "SUPERSEDED"
    late = env.post(f"/estimates/{v1['id']}/approve", env.customer, {})
    assert (late.status_code, _code(late)) == (409, "ESTIMATE_NOT_AWAITING_APPROVAL")
    history = env.get(f"/requests/{req.id}/estimates", env.customer).json()
    assert [(e["version"], e["status"]) for e in history["items"]] == [
        (2, "AWAITING_APPROVAL"),
        (1, "SUPERSEDED"),
    ]


def test_customers_and_technicians_never_see_drafts(env: Env) -> None:
    req = _accepted(env)
    est = _create(env, req)
    assert env.get(f"/requests/{req.id}/estimates", env.customer).json()["total"] == 0
    assert env.get(f"/estimates/{est['id']}", env.customer).status_code == 404
    assert env.get(f"/estimates/{est['id']}", env.technician).status_code == 404
    assert env.get(f"/requests/{req.id}/estimates", env.dispatcher).json()["total"] == 1
    _submit(env, est)
    assert env.get(f"/estimates/{est['id']}", env.technician).status_code == 200


def test_closed_request_gets_no_new_versions(env: Env) -> None:
    for status in ("COMPLETED", "CLOSED", "CANCELED"):
        req = env.request(status)
        resp = env.post(f"/requests/{req.id}/estimates", env.dispatcher, _body())
        assert (resp.status_code, _code(resp)) == (409, "REQUEST_NOT_ESTIMABLE")


# --- EST-03: customer decisions ---------------------------------------------------------


def test_customer_approves_and_the_decision_is_audited(env: Env) -> None:
    req = env.request("TRIAGED")
    est = _sent(env, req)
    resp = env.post(f"/estimates/{est['id']}/approve", env.customer, {})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "APPROVED"
    assert data["decided_by_user_id"] == str(env.w.customer_a.id)
    assert data["decided_by_name"] == env.w.customer_a.full_name and data["decided_at"]
    event = env.db.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "estimate.approved", AuditEvent.object_id == est["id"]
        )
    )
    assert event is not None and event.actor_user_id == env.w.customer_a.id
    assert event.after is not None and event.after["version"] == 1
    twice = env.post(f"/estimates/{est['id']}/approve", env.customer, {})
    assert (twice.status_code, _code(twice)) == (409, "ESTIMATE_NOT_AWAITING_APPROVAL")


def test_reject_needs_a_reason(env: Env) -> None:
    req = env.request("TRIAGED")
    est = _sent(env, req)
    assert env.post(f"/estimates/{est['id']}/reject", env.customer, {}).status_code == 422
    assert (
        env.post(f"/estimates/{est['id']}/reject", env.customer, {"reason": "  "}).status_code
        == 422
    )
    resp = env.post(f"/estimates/{est['id']}/reject", env.customer, {"reason": "Too expensive"})
    assert resp.status_code == 200
    assert (resp.json()["status"], resp.json()["rejection_reason"]) == ("REJECTED", "Too expensive")


def test_only_the_requests_customer_decides(env: Env) -> None:
    req = env.request("TRIAGED")
    est = _sent(env, req)
    path = f"/estimates/{est['id']}/approve"
    assert env.post(path, env.customer2, {}).status_code == 404  # another customer
    assert env.post(path, env.dispatcher, {}).status_code == 403  # staff cannot approve
    other_org = env.post(path, env.h(env.w.multi, env.w.org_b), {})
    assert other_org.status_code == 404  # another org: not found
    assert env.get(f"/estimates/{est['id']}", env.h(env.w.admin_b, env.w.org_b)).status_code == 404


def test_decision_is_idempotent_with_a_key(env: Env) -> None:
    req = env.request("TRIAGED")
    est = _sent(env, req)
    key = f"approve-{uuid.uuid4()}"
    hdrs = {**env.customer, "Idempotency-Key": key}
    first = env.post(f"/estimates/{est['id']}/approve", hdrs, {})
    again = env.post(f"/estimates/{est['id']}/approve", hdrs, {})
    assert (first.status_code, again.status_code) == (200, 200)
    assert first.json() == again.json()
    other = env.post(f"/estimates/{est['id']}/reject", hdrs, {"reason": "Changed my mind"})
    assert (other.status_code, _code(other)) == (409, "IDEMPOTENCY_KEY_REUSED")
    decisions = env.db.scalars(
        select(AuditEvent.action).where(
            AuditEvent.object_id == est["id"],
            AuditEvent.action.in_(("estimate.approved", "estimate.rejected")),
        )
    ).all()
    assert decisions == ["estimate.approved"]


# --- EST-04: work start --------------------------------------------------------------------


def test_without_a_sent_estimate_work_may_start(env: Env) -> None:
    req = _accepted(env)
    _create(env, req)  # a draft is not sent: it does not block
    assert _offers_start(env, req)
    assert env.move(req.id, env.technician, "IN_PROGRESS").status_code == 200


def test_waiting_estimate_blocks_start_until_approved(env: Env) -> None:
    req = _accepted(env)
    est = _sent(env, req)
    assert not _offers_start(env, req)
    resp = env.move(req.id, env.technician, "IN_PROGRESS")
    assert (resp.status_code, _code(resp)) == (409, "ESTIMATE_NOT_APPROVED")
    assert env.post(f"/estimates/{est['id']}/approve", env.customer, {}).status_code == 200
    assert _offers_start(env, req)
    assert env.move(req.id, env.technician, "IN_PROGRESS").status_code == 200


def test_rejected_estimate_must_be_replaced_or_withdrawn(env: Env) -> None:
    req = _accepted(env)
    est = _sent(env, req)
    env.post(f"/estimates/{est['id']}/reject", env.customer, {"reason": "Too expensive"})
    resp = env.move(req.id, env.technician, "IN_PROGRESS")
    assert (resp.status_code, _code(resp)) == (409, "ESTIMATE_NOT_APPROVED")
    assert env.post(f"/estimates/{est['id']}/withdraw", env.dispatcher, {}).status_code == 422
    withdrawn = env.post(
        f"/estimates/{est['id']}/withdraw", env.dispatcher, {"reason": "Customer pays later"}
    )
    assert withdrawn.status_code == 200 and withdrawn.json()["status"] == "SUPERSEDED"
    assert env.move(req.id, env.technician, "IN_PROGRESS").status_code == 200


def test_approval_does_not_carry_over_to_a_new_version(env: Env) -> None:
    req = _accepted(env)
    v1 = _sent(env, req)
    assert env.post(f"/estimates/{v1['id']}/approve", env.customer, {}).status_code == 200
    _sent(env, req, minutes=120)  # v2 replaces the approved v1
    resp = env.move(req.id, env.technician, "IN_PROGRESS")
    assert (resp.status_code, _code(resp)) == (409, "ESTIMATE_NOT_APPROVED")
    assert resp.json()["error"]["details"]["version"] == 2


def test_approved_estimate_cannot_be_withdrawn(env: Env) -> None:
    req = env.request("TRIAGED")
    est = _sent(env, req)
    env.post(f"/estimates/{est['id']}/approve", env.customer, {})
    resp = env.post(f"/estimates/{est['id']}/withdraw", env.dispatcher, {"reason": "Oops"})
    assert (resp.status_code, _code(resp)) == (409, "ESTIMATE_NOT_WITHDRAWABLE")


def test_timeline_shows_versions_and_decisions(env: Env) -> None:
    req = env.request("TRIAGED")
    est = _sent(env, req)
    env.post(f"/estimates/{est['id']}/approve", env.customer, {})
    customer = [e["kind"] for e in env.get(f"/requests/{req.id}", env.customer).json()["timeline"]]
    assert "ESTIMATE_SENT" in customer and "ESTIMATE_APPROVED" in customer
    assert "ESTIMATE_DRAFTED" not in customer
    staff = [e["kind"] for e in env.get(f"/requests/{req.id}", env.dispatcher).json()["timeline"]]
    assert "ESTIMATE_DRAFTED" in staff


def test_one_current_version_per_request_in_the_database(env: Env) -> None:
    req = env.request("TRIAGED")
    _sent(env, req)
    env.db.expire_all()
    est = env.db.scalar(select(Estimate).where(Estimate.request_id == req.id))
    assert est is not None
    with pytest.raises(IntegrityError):
        env.db.execute(
            text(
                "INSERT INTO estimates (organization_id, request_id, version, status, "
                "created_by_user_id) VALUES (:org, :req, 2, 'AWAITING_APPROVAL', :user)"
            ),
            {"org": est.organization_id, "req": req.id, "user": est.created_by_user_id},
        )
    env.db.rollback()
