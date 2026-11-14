"""Request detail fixes from the manual check: the last visit of a finished request, triage
changes visible to the customer without the reason, the default visit start, note summaries.
"""

import uuid
from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

from app.models import OrgWorkingHours
from tests.factories import make_assignment, make_category
from tests.request_env import Env


def test_completed_request_shows_the_last_visit(env: Env) -> None:
    req = env.request("COMPLETED")
    visit = make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="COMPLETED")
    for hdrs in (env.customer, env.dispatcher, env.technician):
        data = env.get(f"/requests/{req.id}", hdrs).json()
        assert data["current_assignment"] is None
        last = data["last_visit"]
        assert last["id"] == str(visit.id)
        assert last["status"] == "COMPLETED"
        assert last["technician_name"] == "tech.a"
        assert datetime.fromisoformat(last["start_at"]) == visit.start_at
    # Another org still gets a plain 404.
    other = env.h(env.w.admin_b, env.w.org_b)
    assert env.get(f"/requests/{req.id}", other).status_code == 404


def test_last_visit_is_empty_while_a_visit_is_active(env: Env) -> None:
    req = env.request("IN_PROGRESS")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="COMPLETED")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="IN_PROGRESS")
    data = env.get(f"/requests/{req.id}", env.customer).json()
    assert data["current_assignment"]["status"] == "IN_PROGRESS"
    assert data["last_visit"] is None


def test_request_without_visits_has_no_last_visit(env: Env) -> None:
    req = env.request("CANCELED")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="CANCELED")
    assert env.get(f"/requests/{req.id}", env.customer).json()["last_visit"] is None


def test_customer_sees_priority_and_category_changes_without_the_reason(env: Env) -> None:
    req = env.request("TRIAGED")
    electrical = make_category(env.db, env.w.org_a, "Electrical")
    resp = env.patch(
        f"/requests/{req.id}/triage",
        env.dispatcher,
        {
            "priority": "HIGH",
            "category_id": str(electrical.id),
            "reason": "Internal: the landlord is a VIP",
        },
    )
    assert resp.status_code == 200, resp.text

    customer = env.get(f"/requests/{req.id}", env.customer)
    assert "VIP" not in customer.text  # the reason never reaches the customer
    entries = {e["kind"]: e for e in customer.json()["timeline"]}
    assert entries["PRIORITY_CHANGED"]["summary"] == "Priority changed: Normal → High"
    assert entries["PRIORITY_CHANGED"]["details"] == {"from": "Normal", "to": "High"}
    assert entries["CATEGORY_CHANGED"]["summary"] == "Category changed: Plumbing → Electrical"
    assert "TRIAGE_UPDATED" not in entries

    staff = env.get(f"/requests/{req.id}", env.dispatcher).json()["timeline"]
    triage = [e for e in staff if e["kind"] == "TRIAGE_UPDATED"]
    assert triage[0]["summary"] == (
        "Priority changed: Normal → High; Category changed: Plumbing → Electrical"
    )
    assert triage[0]["details"]["after"]["reason"] == "Internal: the landlord is a VIP"


def test_priority_only_change_gives_one_customer_entry(env: Env) -> None:
    req = env.request("TRIAGED")
    env.patch(f"/requests/{req.id}/triage", env.dispatcher, {"priority": "LOW", "reason": "Wait"})
    kinds = [e["kind"] for e in env.get(f"/requests/{req.id}", env.customer).json()["timeline"]]
    assert "PRIORITY_CHANGED" in kinds and "CATEGORY_CHANGED" not in kinds


def test_duplicate_mark_stays_internal(env: Env) -> None:
    original = env.request("TRIAGED")
    req = env.request("TRIAGED", title="Same leak again")
    resp = env.post(
        f"/requests/{req.id}/duplicate",
        env.dispatcher,
        {"duplicate_of_id": str(original.id), "reason": "Same leak, reported twice"},
    )
    assert resp.status_code in (200, 201), resp.text
    customer = env.get(f"/requests/{req.id}", env.customer)
    assert "Same leak, reported twice" not in customer.text
    assert all(e["kind"] != "DUPLICATE_MARKED" for e in customer.json()["timeline"])


def test_plain_note_is_not_called_note_note(env: Env) -> None:
    req = env.request("IN_PROGRESS")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="IN_PROGRESS")
    resp = env.post(
        f"/requests/{req.id}/notes",
        env.technician,
        {
            "body": "Checked the drain",
            "visibility": "PUBLIC",
            "client_command_id": str(uuid.uuid4()),
        },
    )
    assert resp.status_code == 201, resp.text
    notes = [
        e
        for e in env.get(f"/requests/{req.id}", env.technician).json()["timeline"]
        if e["kind"] == "NOTE"
    ]
    assert [n["summary"] for n in notes] == ["Note"]


def _office_hours(env: Env) -> None:
    for weekday in range(5):
        env.db.add(
            OrgWorkingHours(
                organization_id=env.w.org_a.id,
                weekday=weekday,
                start_time=time(9),
                end_time=time(18),
            )
        )
    env.db.commit()


def test_dispatcher_gets_a_default_visit_start_in_working_time(env: Env) -> None:
    _office_hours(env)
    req = env.request("TRIAGED")
    data = env.get(f"/requests/{req.id}", env.dispatcher).json()
    start = datetime.fromisoformat(data["default_visit_start"])
    local = start.astimezone(ZoneInfo(env.w.org_a.timezone))
    assert start > datetime.now(UTC)
    assert local.weekday() < 5
    assert local.minute in (0, 30) and local.second == 0
    assert time(9) <= local.time() <= time(17)  # the 1-hour test category still fits
    # Customers and technicians do not get it; final requests neither.
    assert env.get(f"/requests/{req.id}", env.customer).json()["default_visit_start"] is None
    closed = env.request("CLOSED")
    assert env.get(f"/requests/{closed.id}", env.dispatcher).json()["default_visit_start"] is None
