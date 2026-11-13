"""Invariants enforced by PostgreSQL itself, independent of API code
(DATA-02, DATA-05, ORG-05, SCHED-03 schema, API-04 schema)."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Assignment,
    AuditEvent,
    InventoryItem,
    MaterialUsage,
    OrganizationMembership,
    Property,
    ServiceCategory,
    ServiceRequest,
    TechnicianProfile,
    WorkNote,
)
from app.models.enums import Role
from tests.factories import World, make_world


@pytest.fixture
def world(db: Session) -> World:
    return make_world(db)


def _category(db: Session, org_id: uuid.UUID, name: str = "General") -> ServiceCategory:
    c = ServiceCategory(organization_id=org_id, name=name, default_duration_minutes=60)
    db.add(c)
    db.commit()
    return c


def _property(db: Session, org_id: uuid.UUID) -> Property:
    p = Property(organization_id=org_id, name="HQ", address="1 Chui Ave")
    db.add(p)
    db.commit()
    return p


def _request(db: Session, org_id: uuid.UUID) -> ServiceRequest:
    r = ServiceRequest(
        organization_id=org_id,
        title="Broken socket",
        description="The socket in room 12 sparks when used.",
        category_id=_category(db, org_id, f"cat-{uuid.uuid4().hex[:6]}").id,
        property_id=_property(db, org_id).id,
        priority="NORMAL",
    )
    db.add(r)
    db.commit()
    return r


def _tech_id(db: Session, org_id: uuid.UUID) -> uuid.UUID:
    return db.query(TechnicianProfile.id).filter_by(organization_id=org_id).scalar()


def _expect_integrity_error(db: Session, add: Callable[[], None]) -> None:
    with pytest.raises(IntegrityError):
        add()
        db.flush()
    db.rollback()


def test_composite_fk_rejects_cross_org_links(db: Session, world: World) -> None:
    cat_b = _category(db, world.org_b.id)
    prop_a = _property(db, world.org_a.id)

    def add() -> None:
        db.add(
            ServiceRequest(
                organization_id=world.org_a.id,
                title="Cross-org link",
                description="This request points at a category of org B.",
                category_id=cat_b.id,
                property_id=prop_a.id,
                priority="LOW",
            )
        )

    _expect_integrity_error(db, add)


def test_customer_of_other_org_cannot_own_property(db: Session, world: World) -> None:
    membership_b = (
        db.query(OrganizationMembership)
        .filter_by(organization_id=world.org_b.id, role=Role.ADMIN.value)
        .one()
    )

    def add() -> None:
        db.add(
            Property(
                organization_id=world.org_a.id,
                name="X",
                address="Y",
                customer_membership_id=membership_b.id,
            )
        )

    _expect_integrity_error(db, add)


def test_audit_events_cannot_be_updated_or_deleted(db: Session, world: World) -> None:
    event = AuditEvent(organization_id=world.org_a.id, action="test.event", object_type="t")
    db.add(event)
    db.commit()
    for sql in ("UPDATE audit_events SET action = 'x'", "DELETE FROM audit_events"):
        with pytest.raises(DBAPIError, match="append-only"):
            db.execute(text(sql))
        db.rollback()
    assert db.query(AuditEvent).count() == 1


def test_inventory_on_hand_cannot_go_negative(db: Session, world: World) -> None:
    item = InventoryItem(
        organization_id=world.org_a.id,
        code="CBL-1",
        name="Cable",
        unit="m",
        on_hand=2,
        unit_price_tyiyn=1500,
    )
    db.add(item)
    db.commit()
    with pytest.raises(IntegrityError):
        db.execute(text("UPDATE inventory_items SET on_hand = on_hand - 3"))
    db.rollback()


def test_request_title_and_description_lengths(db: Session, world: World) -> None:
    good = _request(db, world.org_a.id)

    def add() -> None:
        db.add(
            ServiceRequest(
                organization_id=world.org_a.id,
                title="Shrt",
                description="too short",
                category_id=good.category_id,
                property_id=good.property_id,
                priority="LOW",
            )
        )

    _expect_integrity_error(db, add)


def test_overlapping_active_assignments_are_rejected(db: Session, world: World) -> None:
    org = world.org_a.id
    tech = _tech_id(db, org)
    day = datetime(2026, 12, 1, tzinfo=UTC)

    def assignment(start_h: int, end_h: int, status: str = "SCHEDULED") -> Assignment:
        return Assignment(
            organization_id=org,
            request_id=_request(db, org).id,
            technician_id=tech,
            start_at=day + timedelta(hours=start_h),
            end_at=day + timedelta(hours=end_h),
            timezone="Asia/Bishkek",
            status=status,
            assigned_by_user_id=world.dispatcher_a.id,
        )

    db.add(assignment(5, 6))
    db.commit()
    db.add(assignment(6, 7))  # touching at 6:00 is fine: half-open [start, end)
    db.commit()
    db.add(assignment(4, 5, status="CANCELED"))  # inactive rows never conflict
    db.commit()
    first_overlap = assignment(5, 7)
    _expect_integrity_error(db, lambda: db.add(first_overlap))


def test_assignment_min_duration_is_30_minutes(db: Session, world: World) -> None:
    org = world.org_a.id
    start = datetime(2026, 12, 2, 5, tzinfo=UTC)
    req = _request(db, org)

    def add() -> None:
        db.add(
            Assignment(
                organization_id=org,
                request_id=req.id,
                technician_id=_tech_id(db, org),
                start_at=start,
                end_at=start + timedelta(minutes=29),
                timezone="Asia/Bishkek",
                assigned_by_user_id=world.dispatcher_a.id,
            )
        )

    _expect_integrity_error(db, add)


@pytest.mark.parametrize("kind", ["note", "usage"])
def test_client_command_id_is_unique_per_org(db: Session, world: World, kind: str) -> None:
    command_id = uuid.uuid4()

    def make(org_id: uuid.UUID, author: uuid.UUID) -> WorkNote | MaterialUsage:
        req = _request(db, org_id)
        if kind == "note":
            return WorkNote(
                organization_id=org_id,
                request_id=req.id,
                author_user_id=author,
                visibility="PUBLIC",
                body="Arrived on site.",
                client_command_id=command_id,
                payload_hash="h",
            )
        item = InventoryItem(
            organization_id=org_id,
            code=f"I-{uuid.uuid4().hex[:6]}",
            name="Fuse",
            unit="pcs",
            on_hand=10,
            unit_price_tyiyn=500,
        )
        db.add(item)
        db.flush()
        return MaterialUsage(
            organization_id=org_id,
            request_id=req.id,
            item_id=item.id,
            technician_id=_tech_id(db, org_id),
            quantity=1,
            unit_price_tyiyn=500,
            total_tyiyn=500,
            client_command_id=command_id,
            payload_hash="h",
            created_by_user_id=author,
        )

    db.add(make(world.org_a.id, world.technician_a.id))
    db.commit()
    duplicate = make(world.org_a.id, world.technician_a.id)
    _expect_integrity_error(db, lambda: db.add(duplicate))

    if kind == "note":  # the same client id in another org is a different command
        db.add(make(world.org_b.id, world.admin_b.id))
        db.commit()


def test_evidence_file_client_command_id_unique(db: Session, world: World) -> None:
    from app.models import EvidenceFile

    req = _request(db, world.org_a.id)
    command_id = uuid.uuid4()

    def file(name: str) -> EvidenceFile:
        return EvidenceFile(
            organization_id=world.org_a.id,
            request_id=req.id,
            kind="EVIDENCE",
            uploaded_by_user_id=world.technician_a.id,
            storage_name=name,
            content_type="image/jpeg",
            size_bytes=100,
            width=10,
            height=10,
            client_command_id=command_id,
            payload_hash="h",
        )

    db.add(file("a.jpg"))
    db.commit()
    dup = file("b.jpg")
    _expect_integrity_error(db, lambda: db.add(dup))
