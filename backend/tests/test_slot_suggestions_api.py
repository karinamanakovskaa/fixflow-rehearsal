"""GET /requests/{id}/slot-suggestions (Smart Slot Finder, WEB-09) on a real database.

World from `tests/sched_env.py`: tech_a and tech2_a have the skill "Pipes" the category
needs, tech3 has none; all work Monday-Friday 09:00-18:00 Asia/Bishkek.
"""

from datetime import date, datetime, timedelta

from app.models import ServiceRequest
from tests.sched_env import BISHKEK, Sched


def _next_workday() -> date:
    """A weekday 1-3 days ahead, always inside the 7-day search range."""
    day = datetime.now(BISHKEK).date() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def _offset(sched: Sched, day: date) -> int:
    """`day` as the `day=` argument of `sched.at` / `sched.assign` (relative to Monday)."""
    return (day - sched.monday).days


def _suggest(sched: Sched, req: ServiceRequest, hdrs: dict[str, str] | None = None):
    return sched.env.get(f"/requests/{req.id}/slot-suggestions", hdrs or sched.env.dispatcher)


def _with_window(sched: Sched, req: ServiceRequest, start: datetime, end: datetime) -> None:
    req.preferred_start_at = start
    req.preferred_end_at = end
    sched.env.db.commit()


def test_three_suggestions_from_qualified_technicians_only(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    resp = _suggest(sched, req)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["duration_minutes"] == 60
    assert body["timezone"] == "Asia/Bishkek"
    items = body["items"]
    assert len(items) == 3
    names = {i["technician_id"] for i in items}
    # One per qualified technician first; tech3 lacks the skill and is never offered.
    assert {str(env.tech_a.id), str(env.tech2_a.id)} <= names
    assert str(sched.tech3.id) not in names
    for item in items:
        start = datetime.fromisoformat(item["start_at"])
        end = datetime.fromisoformat(item["end_at"])
        assert end - start == timedelta(minutes=60)
        assert start.astimezone(BISHKEK).minute in (0, 30)
        assert "NO_PREFERRED_WINDOW" in item["reasons"]
        assert "NO_SLA_DUE" in item["reasons"]


def test_technician_on_vacation_is_not_suggested(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    now = datetime.now(BISHKEK)
    resp = env.post(
        f"/admin/technicians/{env.tech_a.id}/time-off",
        env.admin,
        {
            "start_at": now.isoformat(),
            "end_at": (now + timedelta(days=8)).isoformat(),
            "reason": "Vacation",
        },
    )
    assert resp.status_code == 201, resp.text
    items = _suggest(sched, req).json()["items"]
    assert items, "tech2_a is still available"
    assert {i["technician_id"] for i in items} == {str(env.tech2_a.id)}


def test_customer_window_wins_and_a_booked_visit_is_avoided(sched: Sched) -> None:
    env = sched.env
    day = _next_workday()
    d = _offset(sched, day)
    # tech2_a already has 14:00-15:00 that day (another request).
    other = sched.triaged("Shower drain is blocked")
    assert sched.assign(other, env.tech2_a, "14:00", "15:00", day=d).status_code == 201

    req = sched.triaged()
    _with_window(sched, req, sched.at("14:00", d), sched.at("16:00", d))
    items = _suggest(sched, req).json()["items"]
    by_tech = {i["technician_id"]: i for i in items}
    first = items[0]
    assert first["in_preferred_window"] is True
    assert "IN_PREFERRED_WINDOW" in first["reasons"]
    # tech_a is free at 14:00 and has no load: ranked first.
    assert first["technician_id"] == str(env.tech_a.id)
    assert datetime.fromisoformat(first["start_at"]) == sched.at("14:00", d)
    # tech2_a: 14:00 and 14:30 overlap the visit; 15:00-16:00 touches it and is offered.
    second = by_tech[str(env.tech2_a.id)]
    assert datetime.fromisoformat(second["start_at"]) == sched.at("15:00", d)
    assert second["in_preferred_window"] is True
    assert second["load_minutes_day"] == 60


def test_a_suggestion_is_accepted_by_the_assignment_endpoint(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    first = _suggest(sched, req).json()["items"][0]
    resp = env.post(
        f"/requests/{req.id}/assignment",
        env.dispatcher,
        {k: first[k] for k in ("technician_id", "start_at", "end_at")},
    )
    assert resp.status_code == 201, resp.text
    # The request is scheduled now: no more suggestions (same rule as assigning).
    again = _suggest(sched, req)
    assert again.status_code == 409


def test_sla_margin_is_reported(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    due = sched.at("12:00", _offset(sched, _next_workday()))
    req.sla_due_at = due
    env.db.commit()
    items = _suggest(sched, req).json()["items"]
    first = items[0]
    assert "BEFORE_SLA_DUE" in first["reasons"]
    end = datetime.fromisoformat(first["end_at"])
    assert first["sla_margin_minutes"] == int((due - end).total_seconds() // 60)


def test_roles_and_org_isolation(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    assert _suggest(sched, req, env.customer).status_code == 403
    assert _suggest(sched, req, env.technician).status_code == 403
    assert _suggest(sched, req, env.admin).status_code == 200
    other_org = env.h(env.w.admin_b, env.w.org_b)
    resp = _suggest(sched, req, other_org)
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] != "FORBIDDEN"


def test_request_that_cannot_be_assigned_is_409(sched: Sched) -> None:
    req = sched.env.request("SUBMITTED")
    resp = _suggest(sched, req)
    assert resp.status_code == 409
