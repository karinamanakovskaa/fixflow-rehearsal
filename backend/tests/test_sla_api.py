"""SLA through the API (SLA-01..06, REQ-04, REQ-05, E2E-07): events written by the real
services, deadlines in request details, list filter/sort, overdue queue, frozen results."""

from datetime import UTC, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.models import AuditEvent, ServiceRequest
from app.models.enums import Priority, SlaEventKind
from app.services import sla
from tests.factories import make_assignment
from tests.request_env import FINAL_NOTE, Env
from tests.sched_env import Sched
from tests.sla_helpers import (
    FAR_MONDAY,
    MONDAY,
    PAST_MONDAY,
    event,
    kinds,
    local,
    office_hours,
    parse,
)

K = SlaEventKind
HOUR = 3600


@pytest.fixture
def sla_env(env: Env) -> Env:
    office_hours(env.db, env.w.org_a)
    return env


def _create(env: Env, priority: str = "NORMAL") -> dict:
    resp = env.post(
        "/requests",
        env.customer,
        {
            "title": "Boiler makes noise",
            "description": "The boiler in the basement makes a loud knocking noise.",
            "category_id": str(env.category_a.id),
            "property_id": str(env.property_a.id),
            "priority": priority,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _sla(env: Env, req_id: object, hdrs: dict[str, str] | None = None) -> dict:
    resp = env.get(f"/requests/{req_id}", hdrs or env.dispatcher)
    assert resp.status_code == 200, resp.text
    return resp.json()["sla"]


def _estimate(env: Env, req_id: object) -> dict:
    body = {"labor_minutes": 60, "labor_rate_tyiyn_per_hour": 100000, "lines": []}
    created = env.post(f"/requests/{req_id}/estimates", env.dispatcher, body)
    assert created.status_code == 201, created.text
    sent = env.post(f"/estimates/{created.json()['id']}/submit", env.dispatcher, {})
    assert sent.status_code == 200, sent.text
    return sent.json()


def _row(env: Env, req_id: object) -> ServiceRequest:
    env.db.expire_all()
    req = env.db.get(ServiceRequest, req_id)
    assert req is not None
    return req


# --- start, details --------------------------------------------------------------------------


def test_new_request_starts_the_clock(sla_env: Env) -> None:
    env = sla_env
    data = _create(env, "HIGH")
    assert data["sla"]["status"] == "ON_TRACK"
    assert data["sla"]["budget_seconds"] == 8 * HOUR
    assert data["sla"]["due_at"] is not None
    assert data["sla"]["timezone"] == "Asia/Bishkek"
    assert kinds(env.db, _row(env, data["id"])) == ["STARTED"]

    staff = _sla(env, data["id"])
    assert [e["kind"] for e in staff["events"]] == ["STARTED"]
    # The cache used by lists equals the exact value of the details.
    assert _row(env, data["id"]).sla_due_at == parse(staff["due_at"])
    # The customer sees the deadline, not the internal history.
    customer = _sla(env, data["id"], env.customer)
    assert customer["due_at"] == staff["due_at"]
    assert customer["events"] == []


def test_deadline_crosses_the_weekend_and_a_holiday_added_later(sla_env: Env) -> None:
    """Owner's examples 1 and 4 through the API: the holiday is added by the admin after
    the request was created, and the open request's deadline moves."""
    env = sla_env
    req = env.request(priority="HIGH")
    friday = MONDAY - timedelta(days=3)
    event(env.db, req, K.STARTED, local(friday, "16:00"))
    assert parse(_sla(env, req.id)["due_at"]) == local(MONDAY, "15:00")

    resp = env.post("/admin/holidays", env.admin, {"day": MONDAY.isoformat(), "name": "Holiday"})
    assert resp.status_code == 201, resp.text
    tuesday = MONDAY + timedelta(days=1)
    assert parse(_sla(env, req.id)["due_at"]) == local(tuesday, "15:00")
    assert _row(env, req.id).sla_due_at == local(tuesday, "15:00")


def test_working_hours_change_moves_open_deadlines(sla_env: Env) -> None:
    env = sla_env
    req = env.request(priority="HIGH")
    event(env.db, req, K.STARTED, local(MONDAY, "09:00"))
    assert parse(_sla(env, req.id)["due_at"]) == local(MONDAY, "17:00")
    intervals = [
        {"weekday": d, "start_time": "08:00", "end_time": "12:00"} for d in range(5)
    ]  # 4 h a day
    resp = env.client.put(
        "/api/v1/admin/working-hours", headers=env.admin, json={"intervals": intervals}
    )
    assert resp.status_code == 200, resp.text
    # HIGH 8 h from Mon 09:00 with 08:00-12:00 days: Mon 3 h, Tue 4 h, Wed 08:00-09:00.
    assert _row(env, req.id).sla_due_at == local(MONDAY + timedelta(days=2), "09:00")


# --- pause while an estimate waits (SLA-03) ----------------------------------------------------


def test_waiting_estimate_pauses_and_the_decision_resumes(sla_env: Env) -> None:
    env = sla_env
    data = _create(env, "HIGH")
    est = _estimate(env, data["id"])
    paused = _sla(env, data["id"])
    assert paused["paused"] is True
    assert paused["due_at"] is None
    assert _row(env, data["id"]).sla_paused_at is not None

    resp = env.post(f"/estimates/{est['id']}/approve", env.customer, {})
    assert resp.status_code == 200, resp.text
    resumed = _sla(env, data["id"])
    assert resumed["paused"] is False
    assert resumed["due_at"] is not None
    assert [e["kind"] for e in resumed["events"]] == ["STARTED", "PAUSED", "RESUMED"]


def test_new_version_keeps_one_pause_and_withdrawal_resumes(sla_env: Env) -> None:
    env = sla_env
    data = _create(env)
    _estimate(env, data["id"])
    v2 = _estimate(env, data["id"])  # supersedes v1 while it is waiting
    assert kinds(env.db, _row(env, data["id"])) == ["STARTED", "PAUSED"]

    resp = env.post(f"/estimates/{v2['id']}/withdraw", env.dispatcher, {"reason": "Wrong price"})
    assert resp.status_code == 200, resp.text
    assert kinds(env.db, _row(env, data["id"])) == ["STARTED", "PAUSED", "RESUMED"]


def test_rejection_resumes_the_clock(sla_env: Env) -> None:
    env = sla_env
    data = _create(env)
    est = _estimate(env, data["id"])
    resp = env.post(f"/estimates/{est['id']}/reject", env.customer, {"reason": "Too expensive"})
    assert resp.status_code == 200, resp.text
    assert _sla(env, data["id"])["paused"] is False


def test_pause_moves_the_deadline_by_the_paused_working_time(sla_env: Env) -> None:
    """Owner's example 5 with the events in the database: HIGH Mon 10:00, paused
    11:00-14:00 -> Tue 12:00."""
    env = sla_env
    req = env.request(priority="HIGH")
    event(env.db, req, K.STARTED, local(MONDAY, "10:00"))
    event(env.db, req, K.PAUSED, local(MONDAY, "11:00"))
    assert _row(env, req.id).sla_due_at is None
    event(env.db, req, K.RESUMED, local(MONDAY, "14:00"))
    assert _row(env, req.id).sla_due_at == local(MONDAY + timedelta(days=1), "12:00")


# --- priority change (SLA-05) -------------------------------------------------------------------


def test_priority_change_is_audited_and_keeps_used_time(sla_env: Env) -> None:
    env = sla_env
    data = _create(env, "NORMAL")
    before = _sla(env, data["id"])
    resp = env.patch(
        f"/requests/{data['id']}/triage", env.dispatcher, {"priority": "HIGH", "reason": "Leak"}
    )
    assert resp.status_code == 200, resp.text
    after = resp.json()["sla"]
    assert after["priority"] == "HIGH"
    assert after["budget_seconds"] == 8 * HOUR
    due_after, due_before = parse(after["due_at"]), parse(before["due_at"])
    assert due_after is not None and due_before is not None
    assert due_after < due_before
    assert after["remaining_seconds"] == 8 * HOUR - after["used_seconds"]
    assert [e["kind"] for e in after["events"]] == ["STARTED", "PRIORITY_CHANGED"]
    assert after["events"][1]["priority"] == "HIGH"

    audit = env.db.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "request.triage_updated",
            AuditEvent.object_id == data["id"],
        )
    )
    assert audit is not None
    assert audit.before is not None and audit.after is not None
    assert (audit.before["priority"], audit.after["priority"]) == ("NORMAL", "HIGH")


def test_priority_change_example_6(sla_env: Env) -> None:
    """Owner's example 6: NORMAL Mon 09:00, HIGH at 13:00 -> Mon 17:00; AT_RISK from 15:00."""
    env = sla_env
    req = env.request(priority="NORMAL")
    event(env.db, req, K.STARTED, local(MONDAY, "09:00"))
    req.priority = "HIGH"
    event(env.db, req, K.PRIORITY_CHANGED, local(MONDAY, "13:00"), Priority.HIGH)
    row = _row(env, req.id)
    assert row.sla_due_at == local(MONDAY, "17:00")
    assert row.sla_at_risk_at == local(MONDAY, "15:00")


def test_category_only_triage_writes_no_sla_event(sla_env: Env) -> None:
    env = sla_env
    data = _create(env, "HIGH")
    resp = env.patch(
        f"/requests/{data['id']}/triage", env.dispatcher, {"priority": "HIGH", "reason": "Same"}
    )
    assert resp.status_code == 422  # NO_CHANGES: nothing happened, nothing recorded
    assert kinds(env.db, _row(env, data["id"])) == ["STARTED"]


# --- reschedule does not reset the SLA -------------------------------------------------------


def test_reschedule_through_triaged_does_not_touch_the_sla(sla_env: Env, sched: Sched) -> None:
    env = sla_env
    req = sched.triaged()
    sla.start(env.db, req, actor_user_id=None)
    env.db.commit()
    due_before = _row(env, req.id).sla_due_at
    sla_before = _sla(env, req.id)

    assert sched.assign(req, env.tech_a, "10:00", "11:00").status_code == 201
    resp = sched.reschedule(req, env.tech2_a, "12:00", "13:00")
    assert resp.status_code == 200, resp.text
    # Unassign (back to TRIAGED) and assign again.
    assert env.move(req.id, env.dispatcher, "TRIAGED", reason="Customer away").status_code == 200
    assert sched.assign(req, env.tech_a, "14:00", "15:00", day=1).status_code == 201

    assert kinds(env.db, req) == ["STARTED"]
    assert _row(env, req.id).sla_due_at == due_before
    sla_after = _sla(env, req.id)
    assert sla_after["due_at"] == sla_before["due_at"]
    assert sla_after["events"] == sla_before["events"]


# --- completion freezes the result, rework continues -----------------------------------------


def test_completion_through_the_api_stops_the_clock(sla_env: Env) -> None:
    env = sla_env
    req = env.request("IN_PROGRESS", priority="HIGH")
    sla.start(env.db, req, actor_user_id=None)
    env.db.commit()
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="IN_PROGRESS")
    env.work_photo(req.id)
    resp = env.move(req.id, env.technician, "COMPLETED", note=FINAL_NOTE)
    assert resp.status_code == 200, resp.text
    data = resp.json()["sla"]
    assert data["final"] is True
    assert data["stopped_at"] is not None
    assert data["status"] == "ON_TRACK"
    row = _row(env, req.id)
    assert row.sla_final_status == "ON_TRACK"
    assert kinds(env.db, row) == ["STARTED", "STOPPED"]


def test_frozen_result_survives_calendar_changes_and_reopen_clears_it(sla_env: Env) -> None:
    env = sla_env
    req = env.request("COMPLETED", priority="HIGH")
    event(env.db, req, K.STARTED, local(PAST_MONDAY, "09:00"))
    event(env.db, req, K.STOPPED, local(PAST_MONDAY + timedelta(days=1), "10:00"))
    frozen = _sla(env, req.id)
    assert (frozen["status"], frozen["remaining_seconds"]) == ("OVERDUE", -2 * HOUR)

    # A holiday on that Monday would turn the result into ON_TRACK if it were recomputed.
    resp = env.post(
        "/admin/holidays", env.admin, {"day": PAST_MONDAY.isoformat(), "name": "Late holiday"}
    )
    assert resp.status_code == 201, resp.text
    still = _sla(env, req.id)
    assert (still["status"], still["remaining_seconds"]) == ("OVERDUE", -2 * HOUR)
    assert still["used_seconds"] == 10 * HOUR

    resp = env.move(req.id, env.customer, "REOPENED", reason="The noise is back")
    assert resp.status_code == 200, resp.text
    reopened = resp.json()["sla"]
    assert reopened["final"] is False
    assert reopened["stopped_at"] is None
    assert _row(env, req.id).sla_final_status is None
    assert kinds(env.db, req) == ["STARTED", "STOPPED", "REOPENED"]


def test_cancel_stops_the_clock(sla_env: Env) -> None:
    env = sla_env
    data = _create(env)
    resp = env.move(data["id"], env.customer, "CANCELED")
    assert resp.status_code == 200, resp.text
    assert resp.json()["sla"]["final"] is True
    assert kinds(env.db, _row(env, data["id"])) == ["STARTED", "STOPPED"]


# --- list filter and sort (REQ-04) --------------------------------------------------------------


def _three_requests(env: Env) -> tuple[ServiceRequest, ServiceRequest, ServiceRequest]:
    """overdue (deadline a week ago), on track (deadline in a year), paused (no deadline)."""
    overdue = env.request(title="Overdue request", priority="HIGH")
    event(env.db, overdue, K.STARTED, local(PAST_MONDAY, "09:00"))
    on_track = env.request(title="On track request", priority="LOW")
    event(env.db, on_track, K.STARTED, local(FAR_MONDAY, "09:00"))
    paused = env.request(title="Paused request", priority="NORMAL")
    event(env.db, paused, K.STARTED, local(FAR_MONDAY, "09:00"))
    event(env.db, paused, K.PAUSED, local(FAR_MONDAY, "10:00"))
    return overdue, on_track, paused


def test_list_filters_by_sla_status(sla_env: Env) -> None:
    env = sla_env
    overdue, on_track, paused = _three_requests(env)
    resp = env.get("/requests", env.dispatcher, sla_status="OVERDUE")
    assert resp.status_code == 200, resp.text
    assert [i["id"] for i in resp.json()["items"]] == [str(overdue.id)]
    assert resp.json()["items"][0]["sla_status"] == "OVERDUE"

    resp = env.get("/requests", env.dispatcher, sla_status=["ON_TRACK", "AT_RISK"])
    assert {i["id"] for i in resp.json()["items"]} == {str(on_track.id), str(paused.id)}
    # The SQL filter and the status shown in each item agree, and agree with the details.
    for item in env.get("/requests", env.dispatcher).json()["items"]:
        assert item["sla_status"] == _sla(env, item["id"])["status"]

    assert env.get("/requests", env.dispatcher, sla_status="LATE").status_code == 422


def test_list_sorts_by_deadline_with_paused_last(sla_env: Env) -> None:
    env = sla_env
    overdue, on_track, paused = _three_requests(env)
    asc = env.get("/requests", env.dispatcher, sort="sla_due_at").json()["items"]
    assert [i["id"] for i in asc] == [str(overdue.id), str(on_track.id), str(paused.id)]
    desc = env.get("/requests", env.dispatcher, sort="-sla_due_at").json()["items"]
    assert [i["id"] for i in desc] == [str(on_track.id), str(overdue.id), str(paused.id)]
    assert asc[2]["sla_due_at"] is None


def test_customer_list_filter_sees_only_own_requests(sla_env: Env) -> None:
    env = sla_env
    _three_requests(env)
    resp = env.get("/requests", env.customer2, sla_status="OVERDUE")
    assert resp.status_code == 200
    assert resp.json()["total"] == 0


# --- overdue queue (SLA-06) ---------------------------------------------------------------------


def test_overdue_queue_lists_open_overdue_requests_for_staff_only(sla_env: Env) -> None:
    env = sla_env
    overdue, _, _ = _three_requests(env)
    done = env.request("COMPLETED", title="Completed late", priority="HIGH")
    event(env.db, done, K.STARTED, local(PAST_MONDAY, "09:00"))
    event(env.db, done, K.STOPPED, local(PAST_MONDAY + timedelta(days=2), "09:00"))

    resp = env.get("/sla/overdue", env.dispatcher)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == 1
    item = body["items"][0]
    assert item["id"] == str(overdue.id)
    assert parse(item["due_at"]) == local(PAST_MONDAY, "17:00")
    assert item["escalated_at"] is None

    assert env.get("/sla/overdue", env.admin).status_code == 200
    assert env.get("/sla/overdue", env.customer).status_code == 403
    assert env.get("/sla/overdue", env.technician).status_code == 403
    # Org B's admin sees org B's (empty) queue, never org A's requests.
    other = env.get("/sla/overdue", env.h(env.w.admin_b, env.w.org_b))
    assert other.status_code == 200
    assert other.json()["total"] == 0


# --- database guards ----------------------------------------------------------------------------


def test_sla_events_are_append_only(sla_env: Env) -> None:
    env = sla_env
    data = _create(env)
    for statement in (
        "UPDATE sla_events SET occurred_at = now() WHERE request_id = :id",
        "DELETE FROM sla_events WHERE request_id = :id",
    ):
        with pytest.raises(DBAPIError, match="append-only"):
            env.db.execute(text(statement), {"id": data["id"]})
        env.db.rollback()


def test_stored_status_matches_python_status_at_the_boundaries(sla_env: Env) -> None:
    """SQL `status_expr` and Python `cached_status` agree around AT_RISK and OVERDUE."""
    env = sla_env
    req = env.request(priority="HIGH")
    event(env.db, req, K.STARTED, local(MONDAY, "09:00"))
    row = _row(env, req.id)
    at_risk, due = row.sla_at_risk_at, row.sla_due_at
    assert at_risk is not None and due is not None
    for moment in (
        at_risk - timedelta(seconds=1),
        at_risk,
        due,
        due + timedelta(seconds=1),
    ):
        moment = moment.astimezone(UTC)
        in_sql = env.db.scalar(select(sla.status_expr(moment)).where(ServiceRequest.id == req.id))
        assert in_sql == sla.cached_status(row, moment).value
    assert sla.cached_status(row, due).value == "AT_RISK"
    assert sla.cached_status(row, due + timedelta(seconds=1)).value == "OVERDUE"
