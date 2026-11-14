"""Reports (REPORT-01..05) on hand-made data with known answers.

Period: Monday 2026-11-02 .. Sunday 2026-11-08, org A timezone Asia/Bishkek (UTC+6).

Requests of org A (created / completed in local time):
  r1 HIGH   Plumbing    property_a   created Mon 10:00, COMPLETED Wed 15:00
  r2 NORMAL Electrical  property_a2  created Tue 01:00 (= Mon 19:00 UTC!), SUBMITTED
  r3 LOW    Plumbing    property_a   created Thu 12:00, TRIAGED, SLA overdue
  r4 NORMAL Plumbing    property_a   created 2026-10-20, CLOSED, completed Fri 10:00
  r6 NORMAL Plumbing    property_a   created 2026-10-01, SCHEDULED (Fri visit)
  r7 NORMAL Plumbing    property_a   created 2026-10-01, SCHEDULED (visit in 2030)

Technicians (availability, period total):
  tech_a  Mon-Fri 09-18 = 2700 min, time off Fri 09-18 -> 2160 available
          visits: r1 COMPLETED Mon 10:00-12:00 (120), r3 SCHEDULED Tue 14:00-15:30 (90),
                  r6 SCHEDULED Fri 10:00-11:30 (90, during the time off), r3 CANCELED
                  Wed 10-12 (not counted), r7 in 2030 (outside)  -> 300 scheduled, 13.9%
  tech2_a Mon 09-13 = 240 available
          visits: r4 COMPLETED Mon 09:00-13:00 (240), r2 SCHEDULED Mon 11:00-12:00 (60)
          -> 300 scheduled, 125.0% (overloaded)
  tech3   inactive profile: excluded from both sums
  totals: 600 / 2400 = 25.0%

Org B has its own request/estimate/material in the same days: never counted for A.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.orm import Session

from app.domain.money import format_kgs
from app.models import (
    Assignment,
    Estimate,
    InventoryItem,
    MaterialUsage,
    Organization,
    Property,
    ServiceCategory,
    ServiceRequest,
    TechnicianProfile,
    TechnicianTimeOff,
    User,
)
from app.models.enums import Role
from tests.factories import (
    add_member,
    make_category,
    make_user,
    membership_of,
    set_availability,
    technician_of,
)
from tests.request_env import Env

BISHKEK = ZoneInfo("Asia/Bishkek")
WEEK = {"date_from": "2026-11-02", "date_to": "2026-11-08"}


def at(day: date | int, hhmm: str) -> datetime:
    """Local Bishkek time; an int means that day of November 2026."""
    d = date(2026, 11, day) if isinstance(day, int) else day
    return datetime.combine(d, time.fromisoformat(hhmm), tzinfo=BISHKEK).astimezone(UTC)


def add_request(
    db: Session,
    org: Organization,
    customer: User,
    prop: Property,
    category: ServiceCategory,
    title: str,
    created: datetime,
    *,
    status: str,
    priority: str = "NORMAL",
    completed: datetime | None = None,
    due: datetime | None = None,
) -> ServiceRequest:
    req = ServiceRequest(
        organization_id=org.id,
        title=title,
        description="Test request with a known creation time.",
        category_id=category.id,
        property_id=prop.id,
        priority=priority,
        status=status,
        customer_membership_id=membership_of(db, org, customer).id,
        created_by_user_id=customer.id,
        created_at=created,
        completed_at=completed,
        sla_due_at=due,
    )
    db.add(req)
    db.flush()
    return req


def add_visit(
    db: Session,
    req: ServiceRequest,
    tech: TechnicianProfile,
    start: datetime,
    end: datetime,
    status: str,
    by: User,
) -> None:
    db.add(
        Assignment(
            organization_id=req.organization_id,
            request_id=req.id,
            technician_id=tech.id,
            start_at=start,
            end_at=end,
            timezone="Asia/Bishkek",
            status=status,
            assigned_by_user_id=by.id,
        )
    )
    db.flush()


def add_estimate(
    db: Session, req: ServiceRequest, total: int, status: str, decided: datetime, by: User
) -> None:
    db.add(
        Estimate(
            organization_id=req.organization_id,
            request_id=req.id,
            version=1,
            status=status,
            labor_total_tyiyn=total - 1000,
            materials_total_tyiyn=1000,
            total_tyiyn=total,
            created_by_user_id=by.id,
            submitted_at=decided - timedelta(days=1),
            decided_at=decided,
        )
    )


def add_usage(
    db: Session,
    req: ServiceRequest,
    item: InventoryItem,
    tech: TechnicianProfile,
    qty: int,
    created: datetime,
    by: User,
) -> None:
    db.add(
        MaterialUsage(
            organization_id=req.organization_id,
            request_id=req.id,
            item_id=item.id,
            technician_id=tech.id,
            quantity=qty,
            unit_price_tyiyn=item.unit_price_tyiyn,
            total_tyiyn=qty * item.unit_price_tyiyn,
            client_command_id=uuid.uuid4(),
            payload_hash="0" * 64,
            created_by_user_id=by.id,
            created_at=created,
        )
    )


def add_item(db: Session, org: Organization, code: str, price: int) -> InventoryItem:
    item = InventoryItem(
        organization_id=org.id, code=code, name=code, unit="pcs", unit_price_tyiyn=price
    )
    db.add(item)
    db.flush()
    return item


@dataclass
class Data:
    electrical: ServiceCategory
    tech3: TechnicianProfile
    r2: ServiceRequest


@pytest.fixture
def data(env: Env) -> Data:
    db, a, b = env.db, env.w.org_a, env.w.org_b
    cust, disp = env.w.customer_a, env.w.dispatcher_a
    electrical = make_category(db, a, "Electrical")
    long_ago = datetime(2026, 10, 1, 4, tzinfo=UTC)
    past = at(1, "09:00")  # a deadline that has passed
    future = datetime(2031, 1, 1, tzinfo=UTC)

    r1 = add_request(db, a, cust, env.property_a, env.category_a, "Leaking kitchen tap",
                     at(2, "10:00"), status="COMPLETED", priority="HIGH",
                     completed=at(4, "15:00"))  # fmt: skip
    r2 = add_request(db, a, env.customer2_a, env.property_a2, electrical, "Socket sparks",
                     at(3, "01:00"), status="SUBMITTED", due=future)  # fmt: skip
    r3 = add_request(db, a, cust, env.property_a, env.category_a, "Slow drain",
                     at(5, "12:00"), status="TRIAGED", priority="LOW", due=past)  # fmt: skip
    r4 = add_request(db, a, cust, env.property_a, env.category_a, "Old pipe burst",
                     at(date(2026, 10, 20), "10:00"), status="CLOSED",
                     completed=at(6, "10:00"), due=past)  # fmt: skip
    r6 = add_request(db, a, cust, env.property_a, env.category_a, "Friday repair",
                     long_ago, status="SCHEDULED")  # fmt: skip
    r7 = add_request(db, a, cust, env.property_a, env.category_a, "Visit far ahead",
                     long_ago, status="SCHEDULED")  # fmt: skip

    tech3_user = make_user(db, "tech3.reports@test.local")
    add_member(db, a, tech3_user, Role.TECHNICIAN)
    tech3 = technician_of(db, a, tech3_user)
    tech3.is_active = False
    set_availability(db, env.tech_a)
    set_availability(db, env.tech2_a, [(0, "09:00", "13:00")])
    set_availability(db, tech3)
    db.add(
        TechnicianTimeOff(
            organization_id=a.id,
            technician_id=env.tech_a.id,
            start_at=at(6, "09:00"),
            end_at=at(6, "18:00"),
        )
    )

    add_visit(db, r1, env.tech_a, at(2, "10:00"), at(2, "12:00"), "COMPLETED", disp)
    add_visit(db, r3, env.tech_a, at(4, "10:00"), at(4, "12:00"), "CANCELED", disp)
    add_visit(db, r3, env.tech_a, at(3, "14:00"), at(3, "15:30"), "SCHEDULED", disp)
    add_visit(db, r6, env.tech_a, at(6, "10:00"), at(6, "11:30"), "SCHEDULED", disp)
    add_visit(db, r7, env.tech_a, datetime(2030, 1, 7, 4, tzinfo=UTC),
              datetime(2030, 1, 7, 5, tzinfo=UTC), "SCHEDULED", disp)  # fmt: skip
    add_visit(db, r4, env.tech2_a, at(2, "09:00"), at(2, "13:00"), "COMPLETED", disp)
    add_visit(db, r2, env.tech2_a, at(2, "11:00"), at(2, "12:00"), "SCHEDULED", disp)
    add_visit(db, r1, tech3, at(2, "09:00"), at(2, "10:00"), "COMPLETED", disp)

    add_estimate(db, r1, 150_000, "APPROVED", at(4, "11:00"), disp)
    add_estimate(db, r4, 200_000, "APPROVED", at(date(2026, 10, 25), "11:00"), disp)
    add_estimate(db, r3, 9_999, "REJECTED", at(5, "13:00"), disp)
    pipe = add_item(db, a, "PIPE", 2_500)
    cable = add_item(db, a, "CABLE", 10_000)
    add_usage(db, r1, pipe, env.tech_a, 2, at(3, "12:00"), env.w.technician_a)
    add_usage(db, r2, cable, env.tech2_a, 1, at(5, "12:00"), env.technician2_a)
    add_usage(db, r4, pipe, env.tech2_a, 3, at(date(2026, 10, 30), "12:00"), disp)

    # Org B: same days, must never appear in org A numbers.
    rb = add_request(db, b, env.w.multi, env.property_b, env.category_b, "Hotel lights off",
                     at(2, "10:00"), status="COMPLETED", completed=at(4, "10:00"),
                     due=past)  # fmt: skip
    add_estimate(db, rb, 777_000, "APPROVED", at(4, "12:00"), env.w.admin_b)
    add_usage_b_item = add_item(db, b, "LAMP", 50_000)
    tech_b_user = make_user(db, "tech.b.reports@test.local")
    add_member(db, b, tech_b_user, Role.TECHNICIAN)
    tech_b = technician_of(db, b, tech_b_user)
    set_availability(db, tech_b)
    add_visit(db, rb, tech_b, at(2, "10:00"), at(2, "17:00"), "COMPLETED", env.w.admin_b)
    add_usage(db, rb, add_usage_b_item, tech_b, 4, at(3, "10:00"), env.w.admin_b)
    db.commit()
    return Data(electrical=electrical, tech3=tech3, r2=r2)


def days(body: dict) -> dict[str, tuple[int, int]]:
    return {d["date"]: (d["created"], d["completed"]) for d in body["days"]}


# --- REPORT-02 ---------------------------------------------------------------------------


def test_daily_counts_per_local_day(env: Env, data: Data) -> None:
    resp = env.get("/reports/daily", env.dispatcher, **WEEK)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["unit"] == "requests"
    assert body["period"]["days"] == 7 and body["period"]["timezone"] == "Asia/Bishkek"
    assert days(body) == {
        "2026-11-02": (1, 0),
        "2026-11-03": (1, 0),  # r2: 01:00 local on Tuesday, still Monday in UTC
        "2026-11-04": (0, 1),
        "2026-11-05": (1, 0),
        "2026-11-06": (0, 1),  # r4 was created in October, completed in the period
        "2026-11-07": (0, 0),
        "2026-11-08": (0, 0),
    }
    assert {p["priority"]: p["count"] for p in body["by_priority"]} == {
        "HIGH": 1,
        "NORMAL": 1,
        "LOW": 1,
    }
    assert [(c["category_name"], c["count"]) for c in body["by_category"]] == [
        ("Plumbing", 2),
        ("Electrical", 1),
    ]


def test_daily_filters_by_category_property_and_technician(env: Env, data: Data) -> None:
    by_cat = env.get("/reports/daily", env.dispatcher, category_id=str(data.electrical.id), **WEEK)
    assert sum(c for c, _ in days(by_cat.json()).values()) == 1
    assert days(by_cat.json())["2026-11-03"] == (1, 0)

    by_prop = env.get("/reports/daily", env.dispatcher, property_id=str(env.property_a.id), **WEEK)
    totals = days(by_prop.json()).values()
    assert (sum(c for c, _ in totals), sum(d for _, d in totals)) == (2, 2)

    by_tech = env.get("/reports/daily", env.dispatcher, technician_id=str(env.tech_a.id), **WEEK)
    body = by_tech.json()
    assert days(body)["2026-11-02"] == (1, 0)  # r1
    assert days(body)["2026-11-04"] == (0, 1)  # r1 completed
    assert days(body)["2026-11-05"] == (1, 0)  # r3 (active visit of tech_a)
    assert days(body)["2026-11-06"] == (0, 0)  # r4 is tech2's


def test_empty_period_returns_zeros(env: Env, data: Data) -> None:
    body = env.get(
        "/reports/daily", env.dispatcher, date_from="2020-01-01", date_to="2020-01-07"
    ).json()
    assert len(body["days"]) == 7
    assert all(d["created"] == 0 and d["completed"] == 0 for d in body["days"])
    assert [p["count"] for p in body["by_priority"]] == [0, 0, 0]
    assert body["by_category"] == []


def test_default_period_is_last_14_days(env: Env, data: Data) -> None:
    body = env.get("/reports/daily", env.dispatcher).json()
    today = datetime.now(BISHKEK).date()
    assert body["period"]["date_to"] == today.isoformat()
    assert body["period"]["date_from"] == (today - timedelta(days=13)).isoformat()
    assert len(body["days"]) == 14


def test_invalid_periods_are_rejected(env: Env) -> None:
    reversed_ = env.get(
        "/reports/daily", env.dispatcher, date_from="2026-11-08", date_to="2026-11-01"
    )
    assert reversed_.status_code == 422
    assert reversed_.json()["error"]["code"] == "INVALID_PERIOD"
    too_long = env.get(
        "/reports/costs", env.dispatcher, date_from="2025-01-01", date_to="2026-11-08"
    )
    assert too_long.status_code == 422
    assert too_long.json()["error"]["code"] == "PERIOD_TOO_LONG"


# --- REPORT-03 ---------------------------------------------------------------------------


def test_utilization_exact_minutes_and_methodology(env: Env, data: Data) -> None:
    resp = env.get("/reports/utilization", env.dispatcher, **WEEK)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    rows = {r["technician_id"]: r for r in body["items"]}
    assert str(data.tech3.id) not in rows  # inactive technician excluded
    assert body["total"] == 2
    a, b = rows[str(env.tech_a.id)], rows[str(env.tech2_a.id)]
    assert (a["scheduled_minutes"], a["available_minutes"]) == (300, 2160)
    assert (a["utilization_pct"], a["overloaded"]) == (13.9, False)
    assert (b["scheduled_minutes"], b["available_minutes"]) == (300, 240)
    assert (b["utilization_pct"], b["overloaded"]) == (125.0, True)  # not capped
    assert body["totals"] == {
        "technicians": 2,
        "scheduled_minutes": 600,
        "available_minutes": 2400,
        "utilization_pct": 25.0,
        "overloaded": False,
    }
    assert "not capped" in body["methodology"].lower()


def test_utilization_filters_and_pages(env: Env, data: Data) -> None:
    page = env.get("/reports/utilization", env.dispatcher, limit=1, offset=1, **WEEK).json()
    assert (len(page["items"]), page["total"], page["offset"]) == (1, 2, 1)
    assert page["totals"]["scheduled_minutes"] == 600  # totals cover every row

    one = env.get("/reports/utilization", env.dispatcher, technician_id=str(env.tech2_a.id), **WEEK)
    assert [r["utilization_pct"] for r in one.json()["items"]] == [125.0]

    electrical = env.get(
        "/reports/utilization", env.dispatcher, category_id=str(data.electrical.id), **WEEK
    ).json()
    assert electrical["totals"]["scheduled_minutes"] == 60  # only r2's visit
    assert electrical["totals"]["available_minutes"] == 2400  # capacity does not change
    assert electrical["totals"]["utilization_pct"] == 2.5

    inactive = env.get(
        "/reports/utilization", env.dispatcher, technician_id=str(data.tech3.id), **WEEK
    )
    assert inactive.json()["totals"]["utilization_pct"] is None
    assert inactive.json()["total"] == 0


# --- REPORT-01 ---------------------------------------------------------------------------


def test_dashboard_numbers(env: Env, data: Data) -> None:
    resp = env.get("/reports/dashboard", env.admin, **WEEK)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    by_status = {s["status"]: s["count"] for s in body["by_status"]}
    assert by_status["COMPLETED"] == 1 and by_status["CLOSED"] == 1
    assert by_status["SUBMITTED"] == 1 and by_status["TRIAGED"] == 1
    assert by_status["SCHEDULED"] == 2 and by_status["CANCELED"] == 0
    assert body["open_count"] == 4  # SUBMITTED + TRIAGED + 2 SCHEDULED
    assert body["overdue_count"] == 1  # r3; r4 is closed, r2 not due yet
    assert body["completed_in_period"] == 2  # r1 and r4
    assert [v["request_title"] for v in body["upcoming_visits"]] == ["Visit far ahead"]
    assert body["upcoming_visits"][0]["technician_name"] == env.w.technician_a.full_name
    assert body["utilization"]["utilization_pct"] == 25.0


def test_dashboard_filters(env: Env, data: Data) -> None:
    body = env.get(
        "/reports/dashboard", env.dispatcher, technician_id=str(env.tech2_a.id), **WEEK
    ).json()
    assert body["upcoming_visits"] == []
    assert body["completed_in_period"] == 1  # r4
    assert body["open_count"] == 1  # r2
    prop = env.get(
        "/reports/dashboard", env.dispatcher, property_id=str(env.property_a2.id), **WEEK
    ).json()
    assert (prop["open_count"], prop["overdue_count"], prop["completed_in_period"]) == (1, 0, 0)


# --- REPORT-04 ---------------------------------------------------------------------------


def test_costs_in_tyiyn(env: Env, data: Data) -> None:
    resp = env.get("/reports/costs", env.dispatcher, **WEEK)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["currency"] == "KGS"
    assert (body["approved_estimates_count"], body["approved_estimates_total_tyiyn"]) == (
        1,
        150_000,
    )
    assert (body["materials_used_count"], body["materials_used_total_tyiyn"]) == (2, 15_000)
    assert body["materials_used_total_display"] == format_kgs(15_000)
    assert "revenue" not in " ".join(body.keys())

    tech = env.get(
        "/reports/costs", env.dispatcher, technician_id=str(env.tech_a.id), **WEEK
    ).json()
    assert tech["approved_estimates_total_tyiyn"] == 150_000
    assert tech["materials_used_total_tyiyn"] == 5_000
    cat = env.get(
        "/reports/costs", env.dispatcher, category_id=str(data.electrical.id), **WEEK
    ).json()
    assert (cat["approved_estimates_total_tyiyn"], cat["materials_used_total_tyiyn"]) == (0, 10_000)


# --- access and isolation -------------------------------------------------------------------


@pytest.mark.parametrize("path", ["dashboard", "daily", "utilization", "costs"])
def test_only_staff_can_read_reports(env: Env, path: str) -> None:
    assert env.get(f"/reports/{path}", env.customer).status_code == 403
    assert env.get(f"/reports/{path}", env.technician).status_code == 403
    assert env.get(f"/reports/{path}", env.dispatcher).status_code == 200
    assert env.get(f"/reports/{path}", env.admin).status_code == 200
    # A user who is not a member of org B cannot read org B reports.
    foreign = env.get(f"/reports/{path}", env.h(env.w.dispatcher_a, env.w.org_b))
    assert foreign.status_code == 404


def test_other_organization_sees_only_its_own_numbers(env: Env, data: Data) -> None:
    admin_b = env.h(env.w.admin_b, env.w.org_b)
    daily = env.get("/reports/daily", admin_b, **WEEK).json()
    assert days(daily)["2026-11-02"] == (1, 0) and days(daily)["2026-11-04"] == (0, 1)
    assert sum(c for c, _ in days(daily).values()) == 1
    costs = env.get("/reports/costs", admin_b, **WEEK).json()
    assert costs["approved_estimates_total_tyiyn"] == 777_000
    assert costs["materials_used_total_tyiyn"] == 200_000
    util = env.get("/reports/utilization", admin_b, **WEEK).json()
    assert util["totals"]["scheduled_minutes"] == 420
    assert util["totals"]["available_minutes"] == 2700
    # Org A ids used as filters in org B match nothing.
    leak = env.get("/reports/utilization", admin_b, technician_id=str(env.tech_a.id), **WEEK)
    assert leak.json()["total"] == 0
    leak_cat = env.get("/reports/daily", admin_b, category_id=str(env.category_a.id), **WEEK)
    assert sum(c for c, _ in days(leak_cat.json()).values()) == 0
