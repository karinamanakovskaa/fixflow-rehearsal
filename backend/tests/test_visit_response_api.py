"""POST /requests/{id}/visit-response — customer visit confirmation (phase 14).

World from `tests/sched_env.py`: tech_a and tech2_a work Monday-Friday 09:00-18:00
Asia/Bishkek; `sched.monday` is next Monday, so every visit here is in the future.
"""

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from app.models import Assignment, AuditEvent, Notification, ServiceRequest
from tests.sched_env import Sched


def _code(resp: Any) -> str:
    return resp.json()["error"]["code"]


def _scheduled(sched: Sched, start: str = "10:00", end: str = "11:00") -> tuple[Any, str]:
    """A request of customer A with a planned visit of tech_a on Monday; (request, visit id)."""
    req = sched.triaged()
    resp = sched.assign(req, sched.env.tech_a, start, end)
    assert resp.status_code == 201, resp.text
    return req, resp.json()["current_assignment"]["id"]


def _answer(
    sched: Sched,
    req: ServiceRequest,
    assignment_id: str,
    response: str = "CONFIRMED",
    *,
    window: tuple[str, str] | None = None,
    comment: str | None = None,
    command_id: str | None = None,
    hdrs: dict[str, str] | None = None,
):
    body: dict[str, object] = {
        "assignment_id": assignment_id,
        "response": response,
        "client_command_id": command_id or str(uuid.uuid4()),
    }
    if window is not None:
        body["preferred_start_at"], body["preferred_end_at"] = window
    if comment is not None:
        body["comment"] = comment
    return sched.env.post(f"/requests/{req.id}/visit-response", hdrs or sched.env.customer, body)


def _notified(sched: Sched, req: ServiceRequest, kind: str) -> set[uuid.UUID]:
    db = sched.env.db
    db.expire_all()
    return set(
        db.scalars(
            select(Notification.recipient_user_id).where(
                Notification.request_id == req.id, Notification.type == kind
            )
        )
    )


# --- access ------------------------------------------------------------------------------------


def test_only_the_requests_customer_answers(sched: Sched) -> None:
    env = sched.env
    req, visit = _scheduled(sched)
    for staff in (env.dispatcher, env.admin, env.technician):
        resp = _answer(sched, req, visit, hdrs=staff)
        assert (resp.status_code, _code(resp)) == (403, "FORBIDDEN_ROLE")
    other_customer = _answer(sched, req, visit, hdrs=env.customer2)
    assert (other_customer.status_code, _code(other_customer)) == (404, "REQUEST_NOT_FOUND")
    other_org = _answer(sched, req, visit, hdrs=env.h(env.w.multi, env.w.org_b))
    assert other_org.status_code == 404
    # Nothing was stored by the refused calls.
    env.db.expire_all()
    stored = env.db.get(Assignment, uuid.UUID(visit))
    assert stored is not None and stored.customer_response is None


def test_allowed_action_is_given_to_the_customer_only(sched: Sched) -> None:
    env = sched.env
    req, _ = _scheduled(sched)

    def actions(hdrs: dict[str, str]) -> set[str]:
        detail = env.get(f"/requests/{req.id}", hdrs).json()
        return {a["action"] for a in detail["allowed_actions"]}

    assert "respond_visit" in actions(env.customer)
    assert "respond_visit" not in actions(env.dispatcher)
    assert "respond_visit" not in actions(env.technician)
    # No visit -> nothing to answer.
    assert "respond_visit" not in {
        a["action"]
        for a in env.get(f"/requests/{sched.triaged().id}", env.customer).json()["allowed_actions"]
    }


# --- confirm / cannot attend -----------------------------------------------------------------


def test_confirm_is_stored_audited_shown_and_notifies_the_technician(sched: Sched) -> None:
    env = sched.env
    req, visit = _scheduled(sched)
    resp = _answer(sched, req, visit, "CONFIRMED", comment="  The guard knows you are coming ")
    assert resp.status_code == 200, resp.text
    answer = resp.json()["current_assignment"]["customer_response"]
    assert answer["response"] == "CONFIRMED"
    assert answer["window_start_at"] is None
    assert answer["comment"] == "The guard knows you are coming"
    # Status and preferred window are not touched.
    assert resp.json()["status"] == "SCHEDULED"
    assert resp.json()["preferred_start_at"] is None

    assert _notified(sched, req, "visit.confirmed") == {env.w.technician_a.id}
    assert _notified(sched, req, "visit.cannot_attend") == set()
    actions = env.db.scalars(select(AuditEvent.action).where(AuditEvent.object_id == visit)).all()
    assert "visit.confirmed" in actions
    # Every role sees the answer in the timeline.
    for hdrs in (env.customer, env.dispatcher, env.technician):
        timeline = env.get(f"/requests/{req.id}", hdrs).json()["timeline"]
        assert [t["kind"] for t in timeline].count("VISIT_CONFIRMED") == 1


def test_cannot_attend_updates_the_window_and_notifies_staff_and_technician(
    sched: Sched,
) -> None:
    env = sched.env
    req, visit = _scheduled(sched)
    window = sched.slot("14:00", "17:00", day=1)
    resp = _answer(sched, req, visit, "CANNOT_ATTEND", window=window, comment="Nobody has the key")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    answer = body["current_assignment"]["customer_response"]
    assert answer["response"] == "CANNOT_ATTEND"
    assert datetime.fromisoformat(answer["window_start_at"]) == datetime.fromisoformat(window[0])
    assert datetime.fromisoformat(body["preferred_start_at"]) == datetime.fromisoformat(window[0])
    assert datetime.fromisoformat(body["preferred_end_at"]) == datetime.fromisoformat(window[1])
    assert body["status"] == "SCHEDULED"  # the visit stays until the dispatcher moves it

    staff = {env.w.dispatcher_a.id, env.w.admin_a.id, env.w.multi.id}
    # The technician learns it too: do not drive to an empty site.
    assert _notified(sched, req, "visit.cannot_attend") == staff | {env.w.technician_a.id}
    tech_note = env.db.scalar(
        select(Notification.title).where(
            Notification.request_id == req.id,
            Notification.recipient_user_id == env.w.technician_a.id,
            Notification.type == "visit.cannot_attend",
        )
    )
    assert tech_note is not None and "wait for a new time" in tech_note

    timeline = env.get(f"/requests/{req.id}", env.technician).json()["timeline"]
    entry = next(t for t in timeline if t["kind"] == "VISIT_RESCHEDULE_ASKED")
    assert entry["details"]["comment"] == "Nobody has the key"


def test_cannot_attend_needs_a_future_window(sched: Sched) -> None:
    req, visit = _scheduled(sched)
    no_window = _answer(sched, req, visit, "CANNOT_ATTEND")
    assert (no_window.status_code, _code(no_window)) == (422, "VALIDATION_ERROR")
    start, end = sched.slot("14:00", "17:00", day=1)
    backwards = _answer(sched, req, visit, "CANNOT_ATTEND", window=(end, start))
    assert backwards.status_code == 422
    past = datetime.now().astimezone() - timedelta(days=1)
    in_past = _answer(
        sched,
        req,
        visit,
        "CANNOT_ATTEND",
        window=(past.isoformat(), (past + timedelta(hours=2)).isoformat()),
    )
    assert (in_past.status_code, _code(in_past)) == (422, "VALIDATION_ERROR")
    with_window = _answer(sched, req, visit, "CONFIRMED", window=(start, end))
    assert with_window.status_code == 422


def test_the_customer_can_change_the_answer(sched: Sched) -> None:
    req, visit = _scheduled(sched)
    assert _answer(sched, req, visit, "CONFIRMED").status_code == 200
    window = sched.slot("14:00", "17:00", day=1)
    changed = _answer(sched, req, visit, "CANNOT_ATTEND", window=window)
    assert changed.status_code == 200
    assert changed.json()["current_assignment"]["customer_response"]["response"] == (
        "CANNOT_ATTEND"
    )
    kinds = [t["kind"] for t in changed.json()["timeline"]]
    assert kinds.count("VISIT_CONFIRMED") == 1 and kinds.count("VISIT_RESCHEDULE_ASKED") == 1
    # The same answer again (new id, e.g. a second click) changes nothing.
    again = _answer(sched, req, visit, "CANNOT_ATTEND", window=window)
    assert again.status_code == 200
    assert [t["kind"] for t in again.json()["timeline"]].count("VISIT_RESCHEDULE_ASKED") == 1


# --- idempotency -------------------------------------------------------------------------------


def test_same_command_returns_the_same_result_other_payload_is_409(sched: Sched) -> None:
    env = sched.env
    req, visit = _scheduled(sched)
    command = str(uuid.uuid4())
    first = _answer(sched, req, visit, "CONFIRMED", command_id=command)
    again = _answer(sched, req, visit, "CONFIRMED", command_id=command)
    assert (first.status_code, again.status_code) == (200, 200)
    assert first.json() == again.json()
    assert len(_notified(sched, req, "visit.confirmed")) == 1
    assert (
        env.db.scalar(
            select(Notification.id).where(
                Notification.request_id == req.id, Notification.type == "visit.confirmed"
            )
        )
        is not None
    )
    other = _answer(
        sched,
        req,
        visit,
        "CANNOT_ATTEND",
        window=sched.slot("14:00", "17:00", day=1),
        command_id=command,
    )
    assert (other.status_code, _code(other)) == (409, "IDEMPOTENCY_KEY_REUSED")
    audits = env.db.scalars(
        select(AuditEvent.action).where(
            AuditEvent.object_id == visit,
            AuditEvent.action.in_(("visit.confirmed", "visit.cannot_attend")),
        )
    ).all()
    assert audits == ["visit.confirmed"]


# --- old or removed visit ----------------------------------------------------------------------


def test_answer_to_a_rescheduled_visit_is_409_and_the_new_visit_has_no_answer(
    sched: Sched,
) -> None:
    env = sched.env
    req, old_visit = _scheduled(sched)
    assert _answer(sched, req, old_visit, "CONFIRMED").status_code == 200
    moved = sched.reschedule(req, env.tech_a, "15:00", "16:00", day=1)
    assert moved.status_code == 200, moved.text
    new_visit = moved.json()["current_assignment"]
    # A new time needs a new confirmation.
    assert new_visit["id"] != old_visit
    assert new_visit["customer_response"] is None

    stale = _answer(sched, req, old_visit, "CONFIRMED")
    assert (stale.status_code, _code(stale)) == (409, "VISIT_CHANGED")
    assert _answer(sched, req, new_visit["id"], "CONFIRMED").status_code == 200


def test_answer_to_a_removed_visit_is_409(sched: Sched) -> None:
    env = sched.env
    req, visit = _scheduled(sched)
    unassigned = env.move(req.id, env.dispatcher, "TRIAGED", reason="The technician is ill")
    assert unassigned.status_code == 200, unassigned.text
    resp = _answer(sched, req, visit, "CONFIRMED")
    assert (resp.status_code, _code(resp)) == (409, "VISIT_CHANGED")


def test_answer_after_the_work_started_is_409(sched: Sched) -> None:
    env = sched.env
    req, visit = _scheduled(sched)
    assert env.move(req.id, env.technician, "ACCEPTED").status_code == 200
    # ACCEPTED keeps the same visit row: the answer is still possible ...
    assert _answer(sched, req, visit, "CONFIRMED").status_code == 200
    # ... but not once the visit time has come.
    a = env.db.get(Assignment, uuid.UUID(visit))
    assert a is not None
    a.start_at = datetime.now().astimezone() - timedelta(minutes=5)
    a.end_at = a.start_at + timedelta(hours=1)
    env.db.commit()
    late = _answer(sched, req, visit, "CONFIRMED", comment="late")
    assert (late.status_code, _code(late)) == (409, "VISIT_ALREADY_STARTED")


# --- dispatcher views: list filter, calendar, Smart Slot Finder --------------------------------


def test_list_filter_and_calendar_show_the_answer(sched: Sched) -> None:
    env = sched.env
    asks, asks_visit = _scheduled(sched, "10:00", "11:00")
    confirmed = sched.triaged("Bathroom tap drips")
    resp = sched.assign(confirmed, env.tech2_a, "10:00", "11:00")
    confirmed_visit = resp.json()["current_assignment"]["id"]
    silent = sched.triaged("Toilet cistern runs")
    assert sched.assign(silent, env.tech_a, "12:00", "13:00").status_code == 201
    window = sched.slot("14:00", "17:00", day=1)
    assert _answer(sched, asks, asks_visit, "CANNOT_ATTEND", window=window).status_code == 200
    assert _answer(sched, confirmed, confirmed_visit, "CONFIRMED").status_code == 200

    def ids(**params: Any) -> set[str]:
        page = env.get("/requests", env.dispatcher, **params).json()
        return {i["id"] for i in page["items"]}

    assert ids(visit_response="CANNOT_ATTEND") == {str(asks.id)}
    assert ids(visit_response="CONFIRMED") == {str(confirmed.id)}
    assert ids(visit_response="NONE") == {str(silent.id)}
    item = next(
        i for i in env.get("/requests", env.dispatcher).json()["items"] if i["id"] == str(asks.id)
    )
    assert item["visit_response"]["response"] == "CANNOT_ATTEND"
    assert item["visit_start_at"] is not None

    schedule = env.get(
        "/schedule", env.dispatcher, date=sched.monday.isoformat(), view="week"
    ).json()
    answers = {
        a["request_id"]: (a["customer_response"] or {}).get("response")
        for t in schedule["technicians"]
        for a in t["assignments"]
    }
    assert answers[str(asks.id)] == "CANNOT_ATTEND"
    assert answers[str(confirmed.id)] == "CONFIRMED"
    assert answers[str(silent.id)] is None


def test_slot_finder_puts_the_customers_new_window_first(sched: Sched) -> None:
    env = sched.env
    req, visit = _scheduled(sched, "10:00", "11:00")
    window = sched.slot("14:00", "17:00", day=1)  # Tuesday afternoon
    resp = _answer(sched, req, visit, "CANNOT_ATTEND", window=window)
    assert resp.status_code == 200, resp.text

    found = env.get(f"/requests/{req.id}/slot-suggestions", env.dispatcher, reschedule="true")
    assert found.status_code == 200, found.text
    items = found.json()["items"]
    assert items
    first = items[0]
    start = datetime.fromisoformat(first["start_at"])
    end = datetime.fromisoformat(first["end_at"])
    # Earlier free slots exist (e.g. Monday 11:00 for tech_a), yet the new window wins.
    assert datetime.fromisoformat(window[0]) <= start
    assert end <= datetime.fromisoformat(window[1])
    assert "IN_PREFERRED_WINDOW" in first["reasons"]
    # The current visit is not offered as its own "new" time.
    assert not any(
        i["technician_id"] == str(env.tech_a.id)
        and datetime.fromisoformat(i["start_at"]) == sched.at("10:00")
        for i in items
    )

    # Booking the suggestion through the reschedule endpoint works and resets the answer.
    moved = env.post(
        f"/requests/{req.id}/assignment/reschedule",
        env.dispatcher,
        {
            **{k: first[k] for k in ("technician_id", "start_at", "end_at")},
            "reason": "Customer asked for Tuesday afternoon",
        },
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["current_assignment"]["customer_response"] is None


def test_reschedule_suggestions_need_a_planned_visit(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    resp = env.get(f"/requests/{req.id}/slot-suggestions", env.dispatcher, reschedule="true")
    assert (resp.status_code, _code(resp)) == (409, "NOTHING_TO_RESCHEDULE")
    customer = env.get(f"/requests/{req.id}/slot-suggestions", env.customer, reschedule="true")
    assert customer.status_code == 403
