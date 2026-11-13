"""Assignments, reschedule, candidates, schedules, availability and time off (phase 4).

SCHED-01..07, LIFE-02, LIFE-03, ROLE-05. Local times are Asia/Bishkek (UTC+6).
"""

from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy import select

from app.models import Assignment, AuditEvent, RequestStatusHistory, ServiceRequest
from app.models.enums import Role
from tests.factories import add_member, make_user, membership_of, technician_of
from tests.request_env import FINAL_NOTE, Env
from tests.sched_env import Sched


def _code(resp) -> str:
    return resp.json()["error"]["code"]


def _rejection_codes(resp) -> list[str]:
    return [r["code"] for r in resp.json()["error"]["details"]["rejections"]]


def _assignments(env: Env, req: ServiceRequest) -> list[Assignment]:
    env.db.expire_all()
    return list(
        env.db.scalars(
            select(Assignment)
            .where(Assignment.request_id == req.id)
            .order_by(Assignment.created_at)
        )
    )


def _history(env: Env, req: ServiceRequest) -> list[tuple[str | None, str]]:
    env.db.expire_all()
    rows = env.db.scalars(
        select(RequestStatusHistory)
        .where(RequestStatusHistory.request_id == req.id)
        .order_by(RequestStatusHistory.created_at)
    )
    return [(h.from_status, h.to_status) for h in rows]


def _status(env: Env, req: ServiceRequest) -> str:
    env.db.expire_all()
    fresh = env.db.get(ServiceRequest, req.id)
    assert fresh is not None
    return fresh.status


# --- assign: the happy path -----------------------------------------------------------------


def test_assign_schedules_the_request_atomically(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    resp = sched.assign(req, env.tech_a, "11:00", "12:00")
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["status"] == "SCHEDULED"
    current = data["current_assignment"]
    assert current["technician_id"] == str(env.tech_a.id)
    assert datetime.fromisoformat(current["start_at"]) == sched.at("11:00")

    [a] = _assignments(env, req)
    assert (a.status, a.is_active, a.timezone) == ("SCHEDULED", True, "Asia/Bishkek")
    assert a.assigned_by_user_id == env.w.dispatcher_a.id
    assert _history(env, req)[-1] == ("TRIAGED", "SCHEDULED")
    actions = set(
        env.db.scalars(
            select(AuditEvent.action).where(AuditEvent.object_id.in_([str(req.id), str(a.id)]))
        )
    )
    assert {"request.transition", "assignment.created"} <= actions


def test_offset_is_converted_to_utc(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    local = sched.at("10:00").astimezone(timezone(timedelta(hours=6)))  # "...T10:00+06:00"
    body = {
        "technician_id": str(env.tech_a.id),
        "start_at": local.isoformat(),
        "end_at": (local + timedelta(hours=1)).isoformat(),
    }
    resp = env.post(f"/requests/{req.id}/assignment", env.dispatcher, body)
    assert resp.status_code == 201, resp.text
    [a] = _assignments(env, req)
    assert a.start_at == sched.at("10:00")


# --- SCHED-03: overlaps on half-open intervals --------------------------------------------


def test_overlapping_visit_of_the_same_technician_is_409(sched: Sched) -> None:
    env = sched.env
    first, second = sched.triaged("First leaking tap"), sched.triaged("Second leaking tap")
    assert sched.assign(first, env.tech_a, "11:00", "12:00").status_code == 201
    resp = sched.assign(second, env.tech_a, "11:30", "12:30")
    assert resp.status_code == 409
    assert _code(resp) == "ASSIGNMENT_CONFLICT"
    assert _status(env, second) == "TRIAGED"
    assert _assignments(env, second) == []


def test_touching_visits_11_12_and_12_13_are_both_fine(sched: Sched) -> None:
    env = sched.env
    first, second = sched.triaged("First leaking tap"), sched.triaged("Second leaking tap")
    assert sched.assign(first, env.tech_a, "11:00", "12:00").status_code == 201
    assert sched.assign(second, env.tech_a, "12:00", "13:00").status_code == 201


def test_same_time_with_another_technician_is_fine(sched: Sched) -> None:
    env = sched.env
    first, second = sched.triaged("First leaking tap"), sched.triaged("Second leaking tap")
    assert sched.assign(first, env.tech_a, "11:00", "12:00").status_code == 201
    assert sched.assign(second, env.tech2_a, "11:00", "12:00").status_code == 201


# --- SCHED-01/02: refusals ------------------------------------------------------------------


def test_missing_skill_is_refused(sched: Sched) -> None:
    req = sched.triaged()
    resp = sched.assign(req, sched.tech3, "11:00", "12:00")
    assert resp.status_code == 409
    assert _code(resp) == "ASSIGNMENT_REJECTED"
    assert _rejection_codes(resp) == ["MISSING_SKILLS"]
    assert resp.json()["error"]["details"]["rejections"][0]["details"]["missing_skills"] == [
        "Pipes"
    ]
    assert _status(sched.env, req) == "TRIAGED"


def test_start_in_the_past_is_refused(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    start = datetime.now(UTC) - timedelta(hours=2)
    resp = env.post(
        f"/requests/{req.id}/assignment",
        env.dispatcher,
        {
            "technician_id": str(env.tech_a.id),
            "start_at": start.isoformat(),
            "end_at": (start + timedelta(hours=1)).isoformat(),
        },
    )
    assert resp.status_code == 422
    assert _code(resp) == "START_IN_PAST"
    assert _status(env, req) == "TRIAGED"


def test_missing_skill_and_past_time_report_both_reasons(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    start = datetime.now(UTC) - timedelta(days=1)
    resp = env.post(
        f"/requests/{req.id}/assignment",
        env.dispatcher,
        {
            "technician_id": str(sched.tech3.id),
            "start_at": start.isoformat(),
            "end_at": (start + timedelta(hours=1)).isoformat(),
        },
    )
    assert resp.status_code == 422
    assert set(_rejection_codes(resp)) == {"MISSING_SKILLS", "START_IN_PAST"}


def test_end_must_be_after_start_and_visit_at_least_30_minutes(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    backwards = sched.assign(req, env.tech_a, "12:00", "11:00")
    assert (backwards.status_code, _code(backwards)) == (422, "END_BEFORE_START")
    empty = sched.assign(req, env.tech_a, "12:00", "12:00")
    assert (empty.status_code, _code(empty)) == (422, "END_BEFORE_START")
    short = sched.assign(req, env.tech_a, "12:00", "12:29")
    assert (short.status_code, _code(short)) == (422, "DURATION_TOO_SHORT")
    exactly_30 = sched.assign(req, env.tech_a, "12:00", "12:30")
    assert exactly_30.status_code == 201


def test_time_without_offset_is_422(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    resp = env.post(
        f"/requests/{req.id}/assignment",
        env.dispatcher,
        {
            "technician_id": str(env.tech_a.id),
            "start_at": "2030-01-07T11:00:00",
            "end_at": "2030-01-07T12:00:00",
        },
    )
    assert (resp.status_code, _code(resp)) == (422, "VALIDATION_ERROR")


def test_visit_must_fit_into_availability(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    for start, end, day in [
        ("17:30", "18:30", 0),  # runs past 18:00
        ("08:30", "09:30", 0),  # starts before 09:00
        ("11:00", "12:00", 5),  # Saturday
        ("23:30", "00:30", 0),  # crosses local midnight (end is next day)
    ]:
        start_at = sched.at(start, day)
        end_at = sched.at(end, day if end > start else day + 1)
        resp = env.post(
            f"/requests/{req.id}/assignment",
            env.dispatcher,
            {
                "technician_id": str(env.tech_a.id),
                "start_at": start_at.isoformat(),
                "end_at": end_at.isoformat(),
            },
        )
        assert resp.status_code == 409, (start, end, resp.text)
        assert _rejection_codes(resp) == ["OUTSIDE_AVAILABILITY"], (start, end)
    # The last minutes of the day are fine: 17:00-18:00.
    assert sched.assign(req, env.tech_a, "17:00", "18:00").status_code == 201


def test_time_off_blocks_assignment(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    resp = env.post(
        f"/admin/technicians/{env.tech_a.id}/time-off",
        env.admin,
        {
            "start_at": sched.at("00:00").isoformat(),
            "end_at": sched.at("00:00", day=1).isoformat(),
            "reason": "Sick leave",
        },
    )
    assert resp.status_code == 201, resp.text
    refused = sched.assign(req, env.tech_a, "11:00", "12:00")
    assert refused.status_code == 409
    assert _rejection_codes(refused) == ["TIME_OFF"]
    # The next day is free again ([start, end) is half-open).
    assert sched.assign(req, env.tech_a, "11:00", "12:00", day=1).status_code == 201


def test_disabled_technician_gets_no_new_jobs(sched: Sched) -> None:
    """ROLE-05: profile flag and membership deactivation both block new assignments."""
    env = sched.env
    req = sched.triaged()
    assert (
        env.patch(f"/admin/technicians/{env.tech_a.id}", env.admin, {"is_active": False})
    ).status_code == 200
    resp = sched.assign(req, env.tech_a, "11:00", "12:00")
    assert resp.status_code == 409
    assert _rejection_codes(resp) == ["TECHNICIAN_INACTIVE"]

    membership = membership_of(env.db, env.w.org_a, env.technician2_a)
    assert (
        env.patch(f"/admin/members/{membership.id}", env.admin, {"is_active": False})
    ).status_code == 200
    resp = sched.assign(req, env.tech2_a, "11:00", "12:00")
    assert resp.status_code == 409
    assert "TECHNICIAN_INACTIVE" in _rejection_codes(resp)
    assert _status(env, req) == "TRIAGED"


def test_technician_of_another_org_is_404(sched: Sched) -> None:
    env = sched.env
    tech_user_b = make_user(env.db, "tech.b@test.local")
    add_member(env.db, env.w.org_b, tech_user_b, Role.TECHNICIAN)
    tech_b = technician_of(env.db, env.w.org_b, tech_user_b)
    req = sched.triaged()
    resp = sched.assign(req, tech_b, "11:00", "12:00")
    assert (resp.status_code, _code(resp)) == (404, "TECHNICIAN_NOT_FOUND")
    assert _status(env, req) == "TRIAGED"


def test_request_of_another_org_is_404(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    resp = sched.assign(req, env.tech_a, "11:00", "12:00", hdrs=env.h(env.w.admin_b, env.w.org_b))
    assert resp.status_code == 404


def test_only_triaged_requests_can_be_assigned(sched: Sched) -> None:
    env = sched.env
    for status in ("SUBMITTED", "SCHEDULED", "COMPLETED", "CANCELED"):
        req = env.request(status)
        resp = sched.assign(req, env.tech_a, "11:00", "12:00")
        assert resp.status_code == 409, (status, resp.text)
        assert _code(resp) == "ILLEGAL_TRANSITION"


def test_customer_and_technician_cannot_assign(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    for hdrs in (env.customer, env.technician):
        resp = sched.assign(req, env.tech_a, "11:00", "12:00", hdrs=hdrs)
        assert (resp.status_code, _code(resp)) == (403, "FORBIDDEN_ROLE")
    assert _status(env, req) == "TRIAGED"


def test_generic_transition_endpoint_still_refuses_scheduled(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    resp = env.move(req.id, env.dispatcher, "SCHEDULED")
    assert (resp.status_code, _code(resp)) == (409, "USE_ASSIGNMENT_ENDPOINT")


# --- LIFE-03 / SCHED-05 / SCHED-06: reschedule, unassign, decline --------------------------


def test_reschedule_moves_the_visit_and_keeps_history(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    resp = sched.reschedule(req, env.tech_a, "14:00", "15:00", reason="Customer asked")
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "SCHEDULED"

    old, new = _assignments(env, req)
    assert (old.status, old.is_active, old.ended_reason) == ("UNASSIGNED", False, "Customer asked")
    assert (new.status, new.is_active, new.start_at) == ("SCHEDULED", True, sched.at("14:00"))
    assert _history(env, req)[-3:] == [
        ("TRIAGED", "SCHEDULED"),
        ("SCHEDULED", "TRIAGED"),
        ("TRIAGED", "SCHEDULED"),
    ]
    rescheduled = env.db.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "assignment.rescheduled", AuditEvent.object_id == str(new.id)
        )
    )
    assert rescheduled is not None
    assert rescheduled.before is not None and rescheduled.before["assignment_id"] == str(old.id)


def test_reschedule_may_overlap_the_slot_it_replaces(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    assert sched.reschedule(req, env.tech_a, "11:30", "12:30").status_code == 200


def test_reschedule_of_an_accepted_visit_to_another_technician(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    assert env.move(req.id, env.technician, "ACCEPTED").status_code == 200
    resp = sched.reschedule(req, env.tech2_a, "11:00", "12:00")
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "SCHEDULED"  # the new technician has to accept
    assert resp.json()["current_assignment"]["technician_id"] == str(env.tech2_a.id)
    old, new = _assignments(env, req)
    assert (old.technician_id, old.status) == (env.tech_a.id, "UNASSIGNED")
    assert (new.technician_id, new.status) == (env.tech2_a.id, "SCHEDULED")
    # The previous technician no longer sees the request.
    assert env.get(f"/requests/{req.id}", env.technician).status_code == 404


def test_failed_reschedule_changes_nothing(sched: Sched) -> None:
    env = sched.env
    req, other = sched.triaged("First leaking tap"), sched.triaged("Second leaking tap")
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    assert sched.assign(other, env.tech_a, "14:00", "15:00").status_code == 201
    history_before = _history(env, req)

    resp = sched.reschedule(req, env.tech_a, "14:30", "15:30")
    assert (resp.status_code, _code(resp)) == (409, "ASSIGNMENT_CONFLICT")
    [a] = _assignments(env, req)
    assert (a.status, a.start_at) == ("SCHEDULED", sched.at("11:00"))
    assert _status(env, req) == "SCHEDULED"
    assert _history(env, req) == history_before


def test_reschedule_needs_a_visit_that_has_not_started(sched: Sched) -> None:
    env = sched.env
    triaged = sched.triaged()
    resp = sched.reschedule(triaged, env.tech_a, "11:00", "12:00")
    assert (resp.status_code, _code(resp)) == (409, "NOTHING_TO_RESCHEDULE")

    started = sched.triaged("Started work on the tap")
    assert sched.assign(started, env.tech_a, "09:00", "10:00").status_code == 201
    assert env.move(started.id, env.technician, "ACCEPTED").status_code == 200
    assert env.move(started.id, env.technician, "IN_PROGRESS").status_code == 200
    resp = sched.reschedule(started, env.tech_a, "15:00", "16:00")
    assert (resp.status_code, _code(resp)) == (409, "NOTHING_TO_RESCHEDULE")


def test_decline_then_reassign_keeps_both_rows(sched: Sched) -> None:
    """SCHED-06: the declined visit stays as history; the slot is free again."""
    env = sched.env
    req = sched.triaged()
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    assert env.move(req.id, env.technician, "TRIAGED", reason="I am sick").status_code == 200
    assert sched.assign(req, env.tech2_a, "11:00", "12:00").status_code == 201
    declined, current = _assignments(env, req)
    assert (declined.status, declined.ended_reason) == ("DECLINED", "I am sick")
    assert (current.technician_id, current.status) == (env.tech2_a.id, "SCHEDULED")
    # The freed slot of tech_a can be used by another request.
    other = sched.triaged("Another leaking tap")
    assert sched.assign(other, env.tech_a, "11:00", "12:00").status_code == 201


def test_unassign_frees_the_slot(sched: Sched) -> None:
    env = sched.env
    req, other = sched.triaged("First leaking tap"), sched.triaged("Second leaking tap")
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    assert env.move(req.id, env.dispatcher, "TRIAGED").status_code == 200
    assert sched.assign(other, env.tech_a, "11:00", "12:00").status_code == 201
    [a] = _assignments(env, req)
    assert a.status == "UNASSIGNED"


def test_completed_and_canceled_visits_are_kept(sched: Sched) -> None:
    env = sched.env
    done, canceled = sched.triaged("Done leaking tap"), sched.triaged("Canceled leaking tap")
    assert sched.assign(done, env.tech_a, "09:00", "10:00").status_code == 201
    for to in ("ACCEPTED", "IN_PROGRESS", "COMPLETED"):
        note = FINAL_NOTE if to == "COMPLETED" else None
        if to == "COMPLETED":
            env.work_photo(done.id)  # LIFE-05
        assert env.move(done.id, env.technician, to, note=note).status_code == 200
    assert sched.assign(canceled, env.tech_a, "11:00", "12:00").status_code == 201
    assert env.move(canceled.id, env.dispatcher, "CANCELED", reason="Duplicate").status_code == 200
    assert [a.status for a in _assignments(env, done)] == ["COMPLETED"]
    assert [a.status for a in _assignments(env, canceled)] == ["CANCELED"]


def test_allowed_actions_offer_assign_and_reschedule_to_staff_only(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()

    def actions(hdrs: dict[str, str]) -> set[str]:
        data = env.get(f"/requests/{req.id}", hdrs).json()
        return {a["action"] for a in data["allowed_actions"]}

    assert "assign" in actions(env.dispatcher)
    assert "reschedule" not in actions(env.dispatcher)
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    assert "reschedule" in actions(env.dispatcher)
    assert "assign" not in actions(env.dispatcher)
    assert {"assign", "reschedule"}.isdisjoint(actions(env.technician))


# --- SCHED-05: candidates ---------------------------------------------------------------------


def _candidates(sched: Sched, req: ServiceRequest, **params: object) -> list[dict]:
    resp = sched.env.get(f"/requests/{req.id}/candidates", sched.env.dispatcher, **params)
    assert resp.status_code == 200, resp.text
    return resp.json()["items"]


def test_candidates_show_skills_availability_load_and_reasons(sched: Sched) -> None:
    env = sched.env
    busy = sched.triaged("Busy leaking tap")
    assert sched.assign(busy, env.tech_a, "11:00", "12:00").status_code == 201
    req = sched.triaged()
    start_at, end_at = sched.slot("11:30", "12:30")
    items = _candidates(sched, req, start_at=start_at, end_at=end_at)

    by_id = {c["technician_id"]: c for c in items}
    assert items[0]["technician_id"] == str(env.tech2_a.id)  # eligible first
    assert by_id[str(env.tech2_a.id)]["eligible"] is True
    assert [r["code"] for r in by_id[str(env.tech_a.id)]["rejections"]] == ["OVERLAPS_ASSIGNMENT"]
    assert by_id[str(env.tech_a.id)]["load"]["visits_day"] == 1
    assert by_id[str(env.tech_a.id)]["load"]["minutes_week"] == 60
    assert by_id[str(sched.tech3.id)]["missing_skills"] == ["Pipes"]
    assert by_id[str(env.tech_a.id)]["skill_names"] == ["Pipes"]

    only = _candidates(sched, req, start_at=start_at, end_at=end_at, eligible_only=True)
    assert [c["technician_id"] for c in only] == [str(env.tech2_a.id)]


def test_candidate_reasons_match_what_assign_answers(sched: Sched) -> None:
    """The list never offers a technician the server refuses, and vice versa."""
    env = sched.env
    busy = sched.triaged("Busy leaking tap")
    assert sched.assign(busy, env.tech_a, "11:00", "12:00").status_code == 201
    env.patch(f"/admin/technicians/{env.tech2_a.id}", env.admin, {"is_active": False})
    req = sched.triaged()
    start_at, end_at = sched.slot("11:30", "12:30")
    for c in _candidates(sched, req, start_at=start_at, end_at=end_at):
        assert c["eligible"] is False
        resp = env.post(
            f"/requests/{req.id}/assignment",
            env.dispatcher,
            {"technician_id": c["technician_id"], "start_at": start_at, "end_at": end_at},
        )
        assert resp.status_code == 409
        assert _rejection_codes(resp) == [r["code"] for r in c["rejections"]]


def test_candidates_without_a_window_check_skills_only(sched: Sched) -> None:
    req = sched.triaged()
    items = _candidates(sched, req)
    assert all(c["time_checked"] is False for c in items)
    assert {c["technician_id"] for c in items if c["eligible"]} == {
        str(sched.env.tech_a.id),
        str(sched.env.tech2_a.id),
    }


def test_candidates_need_both_ends_of_the_window_and_staff_role(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    start_at, _ = sched.slot("11:00", "12:00")
    resp = env.get(f"/requests/{req.id}/candidates", env.dispatcher, start_at=start_at)
    assert (resp.status_code, _code(resp)) == (422, "WINDOW_INCOMPLETE")
    assert env.get(f"/requests/{req.id}/candidates", env.technician).status_code == 403
    assert env.get(f"/requests/{req.id}/candidates", env.customer).status_code == 403


# --- SCHED-07: day and week schedules ---------------------------------------------------------


def test_day_schedule_for_dispatcher(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    resp = env.get("/schedule", env.dispatcher, date=sched.monday.isoformat(), view="day")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["timezone"] == "Asia/Bishkek"
    assert datetime.fromisoformat(data["start_at"]) == sched.at("00:00")
    assert datetime.fromisoformat(data["end_at"]) == sched.at("00:00", day=1)
    rows = {t["technician_id"]: t for t in data["technicians"]}
    assert set(rows) == {str(env.tech_a.id), str(env.tech2_a.id), str(sched.tech3.id)}
    tech_a = rows[str(env.tech_a.id)]
    [window] = tech_a["availability"]
    assert datetime.fromisoformat(window["start_at"]) == sched.at("09:00")
    [visit] = tech_a["assignments"]
    assert (visit["request_id"], visit["status"], visit["conflicts"]) == (
        str(req.id),
        "SCHEDULED",
        [],
    )
    assert tech_a["has_conflicts"] is False


def test_week_schedule_covers_monday_to_sunday(sched: Sched) -> None:
    env = sched.env
    req, other = sched.triaged("Monday leaking tap"), sched.triaged("Friday leaking tap")
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    assert sched.assign(other, env.tech_a, "11:00", "12:00", day=4).status_code == 201
    wednesday = sched.monday + timedelta(days=2)
    data = env.get(
        "/schedule",
        env.dispatcher,
        date=wednesday.isoformat(),
        view="week",
        technician_id=str(env.tech_a.id),
    ).json()
    assert data["days"][0] == sched.monday.isoformat() and len(data["days"]) == 7
    [row] = data["technicians"]
    assert len(row["availability"]) == 5  # Monday-Friday
    assert [a["request_id"] for a in row["assignments"]] == [str(req.id), str(other.id)]


def test_technician_sees_only_own_schedule(sched: Sched) -> None:
    env = sched.env
    params = {"date": sched.monday.isoformat()}
    data = env.get("/schedule", env.technician, **params).json()
    assert [t["technician_id"] for t in data["technicians"]] == [str(env.tech_a.id)]
    other = env.get("/schedule", env.technician, technician_id=str(env.tech2_a.id), **params)
    assert other.status_code == 404
    assert env.get("/schedule", env.customer, **params).status_code == 403


def test_schedule_flags_time_off_and_disabled_technician_as_conflicts(sched: Sched) -> None:
    """Time off may be added over an existing visit; the dispatcher then sees a conflict."""
    env = sched.env
    req = sched.triaged()
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    resp = env.post(
        f"/admin/technicians/{env.tech_a.id}/time-off",
        env.admin,
        {
            "start_at": sched.at("10:00").isoformat(),
            "end_at": sched.at("13:00").isoformat(),
            "reason": "Doctor",
        },
    )
    assert resp.status_code == 201
    env.patch(f"/admin/technicians/{env.tech_a.id}", env.admin, {"is_active": False})
    data = env.get(
        "/schedule",
        env.dispatcher,
        date=sched.monday.isoformat(),
        technician_id=str(env.tech_a.id),
    ).json()
    [row] = data["technicians"]
    assert row["has_conflicts"] is True
    assert row["assignments"][0]["conflicts"] == ["TIME_OFF", "TECHNICIAN_INACTIVE"]
    assert row["time_off"][0]["reason"] == "Doctor"


def test_schedule_hides_ended_visits_unless_asked(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    assert env.move(req.id, env.dispatcher, "TRIAGED").status_code == 200
    params = {"date": sched.monday.isoformat(), "technician_id": str(env.tech_a.id)}
    row = env.get("/schedule", env.dispatcher, **params).json()["technicians"][0]
    assert row["assignments"] == []
    row = env.get("/schedule", env.dispatcher, include_ended=True, **params).json()["technicians"][
        0
    ]
    assert [(a["status"], a["is_active"], a["conflicts"]) for a in row["assignments"]] == [
        ("UNASSIGNED", False, [])
    ]


# --- SCHED-01: admin availability and time off ----------------------------------------------


def test_admin_replaces_availability_with_audit(sched: Sched) -> None:
    env = sched.env
    body = {"intervals": [{"weekday": 0, "start_time": "09:00", "end_time": "13:00"}]}
    resp = env.client.put(
        f"/api/v1/admin/technicians/{env.tech_a.id}/availability", headers=env.admin, json=body
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["availability"] == [
        {"weekday": 0, "start_time": "09:00:00", "end_time": "13:00:00"}
    ]
    req = sched.triaged()
    assert _rejection_codes(sched.assign(req, env.tech_a, "14:00", "15:00")) == [
        "OUTSIDE_AVAILABILITY"
    ]
    assert sched.assign(req, env.tech_a, "12:00", "13:00").status_code == 201
    event = env.db.scalar(
        select(AuditEvent).where(AuditEvent.action == "technician.availability_replaced")
    )
    assert event is not None and event.object_id == str(env.tech_a.id)


def test_availability_validation_and_roles(sched: Sched) -> None:
    env = sched.env
    url = f"/api/v1/admin/technicians/{env.tech_a.id}/availability"
    overlapping = {
        "intervals": [
            {"weekday": 0, "start_time": "09:00", "end_time": "13:00"},
            {"weekday": 0, "start_time": "12:00", "end_time": "18:00"},
        ]
    }
    assert env.client.put(url, headers=env.admin, json=overlapping).status_code == 422
    assert env.client.put(url, headers=env.dispatcher, json={"intervals": []}).status_code == 403
    other_org = env.client.put(
        url, headers=env.h(env.w.admin_b, env.w.org_b), json={"intervals": []}
    )
    assert other_org.status_code == 404


def test_time_off_list_validate_and_delete(sched: Sched) -> None:
    env = sched.env
    url = f"/admin/technicians/{env.tech_a.id}/time-off"
    start, end = sched.at("00:00").isoformat(), sched.at("00:00", day=3).isoformat()
    backwards = env.post(url, env.admin, {"start_at": end, "end_at": start})
    assert backwards.status_code == 422
    created = env.post(url, env.admin, {"start_at": start, "end_at": end, "reason": "Vacation"})
    assert created.status_code == 201
    listed = env.get(url, env.admin).json()
    assert listed["total"] == 1 and listed["items"][0]["reason"] == "Vacation"

    time_off_id = created.json()["id"]
    item_url = f"/api/v1{url}/{time_off_id}"
    assert env.client.delete(item_url, headers=env.dispatcher).status_code == 403
    assert env.client.delete(item_url, headers=env.admin).status_code == 204
    assert env.get(url, env.admin).json()["total"] == 0
    actions = set(env.db.scalars(select(AuditEvent.action)))
    assert {"technician.time_off_added", "technician.time_off_removed"} <= actions


def test_reschedule_needs_a_reason(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    for reason in (None, "", "  "):
        resp = sched.reschedule(req, env.tech_a, "14:00", "15:00", reason=reason)
        assert resp.status_code == 422, reason
    [a] = _assignments(env, req)
    assert (a.status, a.start_at) == ("SCHEDULED", sched.at("11:00"))
    offered = env.get(f"/requests/{req.id}", env.dispatcher).json()["allowed_actions"]
    reschedule = next(a for a in offered if a["action"] == "reschedule")
    assert reschedule["reason_required"] is True
