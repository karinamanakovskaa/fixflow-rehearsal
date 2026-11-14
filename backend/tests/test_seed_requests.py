"""Full demo data set (SEED-01..04): volumes, every status, consistent history, SLA states,
the requests used in the demo video, idempotency.

Most checks run for several "now" moments (weekday, Friday evening, Saturday, Monday
before work, an org holiday): the demo dates are relative to the seed moment, so the data
must stay valid whatever day a reviewer runs it.
"""

import uuid
from datetime import UTC, datetime
from itertools import pairwise
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import seed_data
from app.domain import lifecycle_rules as rules
from app.models import (
    Asset,
    AssetServiceHistory,
    Assignment,
    AuditEvent,
    Base,
    Estimate,
    EvidenceFile,
    Feedback,
    InventoryItem,
    MaintenancePlan,
    MaterialUsage,
    Notification,
    OrganizationMembership,
    Property,
    RequestStatusHistory,
    ServiceCategory,
    ServiceRequest,
    SlaEscalation,
    TechnicianProfile,
    User,
    WorkNote,
)
from app.models.enums import (
    ACTIVE_ASSIGNMENT_STATUSES,
    EstimateStatus,
    FileKind,
    Priority,
    RequestStatus,
    SlaStatus,
)
from app.seeding import run_seed, seed_uuid
from app.services import maintenance, sla
from app.services.files import file_path
from tests.factories import headers, login_token

BISHKEK = ZoneInfo("Asia/Bishkek")


def _bishkek(day: int, hhmm: str) -> datetime:
    hours, minutes = map(int, hhmm.split(":"))
    return datetime(2026, 11, day, hours, minutes, tzinfo=BISHKEK).astimezone(UTC)


MOMENTS = {
    "wednesday-morning": _bishkek(18, "10:30"),
    "friday-evening": _bishkek(13, "17:45"),
    "saturday": _bishkek(14, "12:00"),
    "monday-before-work": _bishkek(23, "08:00"),
    "holiday": _bishkek(20, "11:00"),
}


def _count(db: Session, model: type[Base]) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def _req(db: Session, key: str) -> ServiceRequest:
    req = db.get(ServiceRequest, seed_uuid("request", key))
    assert req is not None, key
    return req


# --- SEED-01 / SEED-03: volumes ----------------------------------------------------------------


def test_reference_volumes_meet_seed_01_and_03(db: Session) -> None:
    run_seed(db, now=MOMENTS["wednesday-morning"])
    roles = db.execute(
        select(
            OrganizationMembership.role, func.count(func.distinct(OrganizationMembership.user_id))
        ).group_by(OrganizationMembership.role)
    ).all()
    by_role = dict(roles)
    assert len(seed_data.ORGANIZATIONS) >= 2
    assert by_role["CUSTOMER"] >= 5
    assert by_role["DISPATCHER"] + by_role["ADMIN"] >= 3
    assert _count(db, TechnicianProfile) >= 6
    assert _count(db, Property) >= 10
    assert _count(db, Asset) >= 15
    assert _count(db, ServiceCategory) >= 8
    assert _count(db, InventoryItem) >= 20
    assert _count(db, MaintenancePlan) >= 3
    low = db.scalars(
        select(InventoryItem.code).where(InventoryItem.on_hand <= InventoryItem.reorder_threshold)
    ).all()
    assert low, "at least one low-stock item (SEED-03)"


def _check_one_maintenance_plan_is_already_due(db: Session, seeded: datetime) -> None:
    today = seeded.astimezone(BISHKEK).date()
    result = maintenance.generate_all(db, today)
    assert result.created >= 1


# --- SEED-02: requests -------------------------------------------------------------------------


def _check_fifty_requests_with_every_status_and_priority(db: Session, seeded: datetime) -> None:
    requests = db.scalars(select(ServiceRequest)).all()
    assert len(requests) >= 50
    assert {r.status for r in requests} == {s.value for s in RequestStatus}
    assert {r.priority for r in requests} == {p.value for p in Priority}
    assert len({r.organization_id for r in requests}) == 2
    assert any(r.maintenance_plan_id is not None for r in requests)


def _check_sla_states_include_at_risk_and_overdue(db: Session, seeded: datetime) -> None:
    requests = db.scalars(select(ServiceRequest)).all()
    states = {sla.cached_status(r, seeded) for r in requests}
    assert {SlaStatus.ON_TRACK, SlaStatus.AT_RISK, SlaStatus.OVERDUE} <= states
    overdue_open = [
        r
        for r in requests
        if r.sla_final_status is None and sla.cached_status(r, seeded) == SlaStatus.OVERDUE
    ]
    # Every overdue open request was escalated exactly once (SLA-06).
    escalations = db.scalars(select(SlaEscalation.request_id)).all()
    assert sorted(escalations) == sorted(r.id for r in overdue_open)
    # A handful of overdue open requests, not a wall of red (about 5 scenario requests;
    # PM visits are left out: the test moves "now" but they are created at the real time).
    scenario_overdue = [r for r in overdue_open if r.maintenance_plan_id is None]
    assert 3 <= len(scenario_overdue) <= 6, [r.title for r in scenario_overdue]
    assert any(r.sla_final_status == SlaStatus.OVERDUE for r in requests), "late and closed"


def _check_estimates_files_feedback_materials(db: Session, seeded: datetime) -> None:
    statuses = set(db.scalars(select(Estimate.status)))
    assert statuses == {s.value for s in EstimateStatus}
    assert _count(db, MaterialUsage) >= 10
    assert _count(db, Feedback) >= 8
    assert _count(db, WorkNote) >= 5
    assert _count(db, AssetServiceHistory) >= 15
    assert _count(db, AuditEvent) >= 100
    files = db.scalars(select(EvidenceFile)).all()
    assert {f.kind for f in files} >= {FileKind.REQUEST.value, FileKind.EVIDENCE.value}
    for f in files:  # the bytes really exist and are images (served by the file endpoint)
        with Image.open(file_path(f)) as img:
            assert img.size == (f.width, f.height)
    for item in db.scalars(select(InventoryItem)):
        assert item.on_hand >= 0


def _check_every_history_is_legal(db: Session, seeded: datetime) -> None:
    roles = {
        (m.organization_id, m.user_id): m.role for m in db.scalars(select(OrganizationMembership))
    }
    for req in db.scalars(select(ServiceRequest)):
        rows = db.scalars(
            select(RequestStatusHistory)
            .where(RequestStatusHistory.request_id == req.id)
            .order_by(RequestStatusHistory.created_at)
        ).all()
        assert rows[0].from_status is None and rows[0].to_status == "SUBMITTED"
        assert rows[0].created_at == req.created_at
        for prev, row in pairwise(rows):
            assert row.from_status == prev.to_status, req.title
            assert prev.created_at < row.created_at <= seeded, req.title
            assert row.actor_user_id is not None
            role = roles[(req.organization_id, row.actor_user_id)]
            assert rules.can_transition(row.from_status, row.to_status, role), (req.title, row)
            if rules.reason_required(row.from_status, row.to_status, role):
                assert row.reason, (req.title, row.to_status)
        assert rows[-1].to_status == req.status
        active = db.scalars(
            select(Assignment).where(Assignment.request_id == req.id, Assignment.is_active)
        ).all()
        holds_visit = req.status in {s.value for s in ACTIVE_ASSIGNMENT_STATUSES}
        assert len(active) == (1 if holds_visit else 0), req.title
        if req.status in ("COMPLETED", "CLOSED"):
            photos = db.scalar(
                select(func.count())
                .select_from(EvidenceFile)
                .where(
                    EvidenceFile.request_id == req.id,
                    EvidenceFile.kind == FileKind.EVIDENCE.value,
                )
            )
            assert photos, req.title
        current = db.scalar(
            select(func.count())
            .select_from(Estimate)
            .where(
                Estimate.request_id == req.id,
                Estimate.status.in_(["AWAITING_APPROVAL", "APPROVED", "REJECTED"]),
            )
        )
        assert (current or 0) <= 1


# --- the demo video (docs/DEMO.md) -------------------------------------------------------------


def _check_requests_for_the_demo_video(db: Session, seeded: datetime) -> None:
    triaged = _req(db, "video-triaged")
    assert triaged.status == "TRIAGED"

    today = _req(db, "video-tech-today")
    assert today.status == "SCHEDULED"
    [visit] = db.scalars(
        select(Assignment).where(Assignment.request_id == today.id, Assignment.is_active)
    ).all()
    assert visit.technician_id == seed_uuid("technician", "alatoo:tech_a")
    assert visit.start_at.astimezone(BISHKEK).date() == seeded.astimezone(BISHKEK).date()

    waiting = _req(db, "video-estimate")
    [estimate] = db.scalars(select(Estimate).where(Estimate.request_id == waiting.id)).all()
    assert estimate.status == "AWAITING_APPROVAL"
    assert waiting.customer_membership_id == seed_uuid("membership", "alatoo:cust_a")
    assert waiting.sla_paused_at is not None  # SLA-03: paused while waiting

    candidate = _req(db, "a-conflict-candidate")
    busy = db.scalars(
        select(Assignment).where(
            Assignment.technician_id == seed_uuid("technician", "alatoo:tech_a"),
            Assignment.is_active,
            Assignment.start_at < candidate.preferred_end_at,
            Assignment.end_at > candidate.preferred_start_at,
        )
    ).all()
    assert len(busy) == 1  # assigning tech_a in the preferred window -> 409 conflict


def test_demo_requests_are_usable_through_the_api(client: TestClient, db: Session) -> None:
    run_seed(db)  # the real clock, as in the demo
    org = seed_uuid("org", "alatoo")
    disp = headers(login_token(client, "dispatcher.a@demo.fixflow.local", "demo-pass-2026"), org)
    tech = headers(login_token(client, "tech.a@demo.fixflow.local", "demo-pass-2026"), org)
    cust = headers(login_token(client, "customer.a@demo.fixflow.local", "demo-pass-2026"), org)

    page = client.get("/api/v1/requests?limit=100", headers=disp).json()
    assert page["total"] >= 35
    mine = client.get("/api/v1/requests?limit=100", headers=tech).json()["items"]
    assert str(seed_uuid("request", "video-tech-today")) in {r["id"] for r in mine}
    estimate_req = seed_uuid("request", "video-estimate")
    estimates = client.get(f"/api/v1/requests/{estimate_req}/estimates", headers=cust).json()
    assert [e["status"] for e in estimates["items"]] == ["AWAITING_APPROVAL"]
    conflict = seed_uuid("request", "a-conflict-candidate")
    detail = client.get(f"/api/v1/requests/{conflict}", headers=disp).json()
    resp = client.post(
        f"/api/v1/requests/{conflict}/assignment",
        headers=disp,
        json={
            "technician_id": str(seed_uuid("technician", "alatoo:tech_a")),
            "start_at": detail["preferred_start_at"],
            "end_at": detail["preferred_end_at"],
        },
    )
    assert resp.status_code == 409, resp.json()
    assert resp.json()["error"]["code"] == "ASSIGNMENT_CONFLICT"


# --- every check at every moment ----------------------------------------------------------------


@pytest.mark.parametrize("moment", list(MOMENTS))
def test_seed_is_complete_and_consistent_at(moment: str, db: Session) -> None:
    now = MOMENTS[moment]
    run_seed(db, now=now)
    _check_fifty_requests_with_every_status_and_priority(db, now)
    _check_sla_states_include_at_risk_and_overdue(db, now)
    _check_estimates_files_feedback_materials(db, now)
    _check_every_history_is_legal(db, now)
    _check_requests_for_the_demo_video(db, now)
    _check_one_maintenance_plan_is_already_due(db, now)  # last: it adds requests


# --- SEED-04: idempotency ----------------------------------------------------------------------


def test_second_seed_run_changes_nothing(db: Session) -> None:
    now = MOMENTS["wednesday-morning"]
    first = run_seed(db, now=now)
    tables = Base.metadata.sorted_tables
    before = {t.name: db.scalar(select(func.count()).select_from(t)) for t in tables}
    stock = dict(db.execute(select(InventoryItem.code, InventoryItem.on_hand)).all())
    again = run_seed(db, now=now)
    after = {t.name: db.scalar(select(func.count()).select_from(t)) for t in tables}
    assert after == before
    assert dict(db.execute(select(InventoryItem.code, InventoryItem.on_hand)).all()) == stock
    assert first["requests_created"] >= 50
    assert again["requests_created"] == 0 and again["pm_requests_created"] == 0


# --- demo notifications: the bell is not empty for any demo role -------------------------------


def test_every_demo_member_has_notifications(db: Session, client: TestClient) -> None:
    now = MOMENTS["wednesday-morning"]
    counts = run_seed(db, now=now)
    assert counts["notifications_created"] > 0
    memberships = db.execute(
        select(OrganizationMembership.user_id, OrganizationMembership.organization_id)
    ).all()
    assert len(memberships) == len(seed_data.MEMBERSHIPS)
    for user_id, org_id in memberships:
        rows = db.scalars(
            select(Notification).where(
                Notification.recipient_user_id == user_id, Notification.organization_id == org_id
            )
        ).all()
        assert len(rows) >= 2, (user_id, org_id)
        assert any(n.read_at is None for n in rows)
        # Linked requests belong to the same org.
        for n in rows:
            if n.request_id is not None:
                req = db.get(ServiceRequest, n.request_id)
                assert req is not None and req.organization_id == org_id
    # Through the API: tech.a sees unread notifications of org A, and only their own.
    org_a = seed_uuid("org", seed_data.ORGANIZATIONS[0]["key"])
    token = login_token(client, "tech.a@demo.fixflow.local", "demo-pass-2026")
    resp = client.get("/api/v1/notifications", headers=headers(token, org_a))
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert len(items) >= 2
    tech_a = seed_uuid("user", "tech_a")
    recipients = set(
        db.scalars(
            select(Notification.recipient_user_id).where(
                Notification.id.in_([uuid.UUID(i["id"]) for i in items])
            )
        )
    )
    assert recipients == {tech_a}
    # Second run: nothing new.
    assert run_seed(db, now=now)["notifications_created"] == 0


# --- phase 14: customer visit confirmation ----------------------------------------------------


def test_demo_visit_answers_are_seeded_and_visible(client: TestClient, db: Session) -> None:
    run_seed(db)  # the real clock, as in the demo
    org = seed_uuid("org", "alatoo")
    disp = headers(login_token(client, "dispatcher.a@demo.fixflow.local", "demo-pass-2026"), org)
    cust = headers(login_token(client, "customer.a@demo.fixflow.local", "demo-pass-2026"), org)

    asks = client.get(
        "/api/v1/requests", headers=disp, params={"visit_response": "CANNOT_ATTEND"}
    ).json()["items"]
    assert str(seed_uuid("request", "video-visit-reschedule")) in {i["id"] for i in asks}
    confirmed = client.get(
        "/api/v1/requests", headers=disp, params={"visit_response": "CONFIRMED"}
    ).json()["items"]
    assert str(seed_uuid("request", "video-visit-confirmed")) in {i["id"] for i in confirmed}

    # customer.a owns both; the answer, its timeline entry and the new window are consistent.
    detail = client.get(
        f"/api/v1/requests/{seed_uuid('request', 'video-visit-reschedule')}", headers=cust
    ).json()
    answer = detail["current_assignment"]["customer_response"]
    assert answer["response"] == "CANNOT_ATTEND"
    assert answer["window_start_at"] == detail["preferred_start_at"]
    assert "VISIT_RESCHEDULE_ASKED" in {t["kind"] for t in detail["timeline"]}
    # The visit is still in the future, so the customer may change the answer.
    assert "respond_visit" in {a["action"] for a in detail["allowed_actions"]}

    # Dispatchers got the "asks to reschedule" notification.
    dispatcher_id = db.scalar(
        select(User.id).where(User.email == "dispatcher.a@demo.fixflow.local")
    )
    kinds = set(
        db.scalars(select(Notification.type).where(Notification.recipient_user_id == dispatcher_id))
    )
    assert "visit.cannot_attend" in kinds
