"""Org administration with audit before/after (ORG-01..05)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent, OrganizationMembership, TechnicianProfile
from tests.factories import World, headers, login_token, make_world

A = "/api/v1/admin"


@pytest.fixture
def world(db: Session) -> World:
    return make_world(db)


@pytest.fixture
def admin_a(client: TestClient, world: World) -> dict[str, str]:
    return headers(login_token(client, "admin.a@test.local"), world.org_a.id)


@pytest.fixture
def admin_b(client: TestClient, world: World) -> dict[str, str]:
    return headers(login_token(client, "admin.b@test.local"), world.org_b.id)


def _events(db: Session, action: str) -> list[AuditEvent]:
    return list(db.scalars(select(AuditEvent).where(AuditEvent.action == action)))


def test_update_settings_writes_audit_before_after(
    client: TestClient, db: Session, world: World, admin_a: dict[str, str]
) -> None:
    resp = client.patch(
        f"{A}/settings", headers=admin_a, json={"name": "Renamed Org", "timezone": "Asia/Almaty"}
    )
    assert resp.status_code == 200
    assert resp.json()["timezone"] == "Asia/Almaty"

    [event] = _events(db, "org.settings_updated")
    assert event.organization_id == world.org_a.id
    assert event.actor_user_id == world.admin_a.id
    assert event.before is not None and event.after is not None
    assert event.before["timezone"] == "Asia/Bishkek"
    assert event.after == {**event.before, "name": "Renamed Org", "timezone": "Asia/Almaty"}
    assert event.request_id == resp.headers["X-Request-ID"]


def test_invalid_timezone_is_422(client: TestClient, admin_a: dict[str, str]) -> None:
    resp = client.patch(f"{A}/settings", headers=admin_a, json={"timezone": "Mars/Olympus"})
    assert resp.status_code == 422


def test_working_hours_replace_with_several_intervals_and_weekend(
    client: TestClient, db: Session, admin_a: dict[str, str]
) -> None:
    body = {
        "intervals": [
            {"weekday": 0, "start_time": "13:00", "end_time": "18:00"},
            {"weekday": 0, "start_time": "09:00", "end_time": "12:00"},
            {"weekday": 5, "start_time": "10:00", "end_time": "14:00"},
        ]
    }
    resp = client.put(f"{A}/working-hours", headers=admin_a, json=body)
    assert resp.status_code == 200
    got = [(i["weekday"], i["start_time"]) for i in resp.json()["intervals"]]
    assert got == [(0, "09:00:00"), (0, "13:00:00"), (5, "10:00:00")]
    assert client.get(f"{A}/working-hours", headers=admin_a).json() == resp.json()
    [event] = _events(db, "org.working_hours_replaced")
    assert event.before == {"intervals": []}
    assert event.after is not None and len(event.after["intervals"]) == 3


@pytest.mark.parametrize(
    "intervals",
    [
        [
            {"weekday": 1, "start_time": "09:00", "end_time": "13:00"},
            {"weekday": 1, "start_time": "12:00", "end_time": "18:00"},
        ],  # overlap
        [{"weekday": 1, "start_time": "18:00", "end_time": "09:00"}],  # reversed
        [{"weekday": 7, "start_time": "09:00", "end_time": "18:00"}],  # no such day
    ],
)
def test_invalid_working_hours_are_422(
    client: TestClient, admin_a: dict[str, str], intervals: list[dict[str, object]]
) -> None:
    resp = client.put(f"{A}/working-hours", headers=admin_a, json={"intervals": intervals})
    assert resp.status_code == 422


def test_holidays_create_list_duplicate_delete(
    client: TestClient, db: Session, admin_a: dict[str, str], admin_b: dict[str, str]
) -> None:
    resp = client.post(
        f"{A}/holidays", headers=admin_a, json={"day": "2026-12-31", "name": "New Year's Eve"}
    )
    assert resp.status_code == 201
    holiday_id = resp.json()["id"]
    dup = client.post(f"{A}/holidays", headers=admin_a, json={"day": "2026-12-31", "name": "X"})
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "HOLIDAY_EXISTS"

    # Org B sees nothing and cannot delete A's holiday.
    assert client.get(f"{A}/holidays", headers=admin_b).json()["total"] == 0
    assert client.delete(f"{A}/holidays/{holiday_id}", headers=admin_b).status_code == 404

    page = client.get(f"{A}/holidays", headers=admin_a).json()
    assert page["total"] == 1 and page["limit"] == 20 and page["offset"] == 0
    assert client.delete(f"{A}/holidays/{holiday_id}", headers=admin_a).status_code == 204
    assert len(_events(db, "org.holiday_added")) == 1
    assert len(_events(db, "org.holiday_removed")) == 1


def test_pagination_limits_are_validated(client: TestClient, admin_a: dict[str, str]) -> None:
    assert client.get(f"{A}/members?limit=101", headers=admin_a).status_code == 422
    assert client.get(f"{A}/members?offset=-1", headers=admin_a).status_code == 422
    page = client.get(f"{A}/members?limit=2&offset=1", headers=admin_a).json()
    assert page["total"] == 5 and len(page["items"]) == 2 and page["offset"] == 1


def test_create_member_new_user_then_login(
    client: TestClient, db: Session, world: World, admin_a: dict[str, str]
) -> None:
    resp = client.post(
        f"{A}/members",
        headers=admin_a,
        json={
            "email": "New.Tech@test.local",
            "full_name": "New Tech",
            "role": "TECHNICIAN",
            "password": "a-strong-pass-1",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["email"] == "new.tech@test.local"
    assert body["technician_profile_id"] is not None
    [event] = _events(db, "membership.created")
    assert event.after is not None and "password" not in str(event.after)
    assert "a-strong-pass-1" not in str(event.after)
    assert login_token(client, "new.tech@test.local", "a-strong-pass-1")

    dup = client.post(
        f"{A}/members",
        headers=admin_a,
        json={"email": "new.tech@test.local", "full_name": "Again", "role": "CUSTOMER"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "MEMBERSHIP_EXISTS"


def test_add_existing_user_from_other_org_keeps_password(
    client: TestClient, world: World, admin_b: dict[str, str]
) -> None:
    resp = client.post(
        f"{A}/members",
        headers=admin_b,
        json={"email": "customer.a@test.local", "full_name": "ignored", "role": "CUSTOMER"},
    )
    assert resp.status_code == 201
    token = login_token(client, "customer.a@test.local")  # original password still works
    me = client.get("/api/v1/me", headers=headers(token)).json()
    assert len(me["memberships"]) == 2


def test_new_user_without_password_is_422(client: TestClient, admin_a: dict[str, str]) -> None:
    resp = client.post(
        f"{A}/members",
        headers=admin_a,
        json={"email": "nopass@test.local", "full_name": "No Pass", "role": "CUSTOMER"},
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "PASSWORD_REQUIRED"


def test_role_change_is_audited_and_creates_technician_profile(
    client: TestClient, db: Session, world: World, admin_a: dict[str, str]
) -> None:
    mid = db.scalars(
        select(OrganizationMembership.id).where(
            OrganizationMembership.user_id == world.dispatcher_a.id
        )
    ).one()
    resp = client.patch(f"{A}/members/{mid}", headers=admin_a, json={"role": "TECHNICIAN"})
    assert resp.status_code == 200
    assert resp.json()["role"] == "TECHNICIAN"
    assert (
        db.scalars(select(TechnicianProfile).where(TechnicianProfile.membership_id == mid))
        .one()
        .is_active
    )

    [event] = _events(db, "membership.role_changed")
    assert event.before is not None and event.after is not None
    assert (event.before["role"], event.after["role"]) == ("DISPATCHER", "TECHNICIAN")

    # Back to dispatcher: the profile is kept for history but deactivated.
    client.patch(f"{A}/members/{mid}", headers=admin_a, json={"role": "DISPATCHER"})
    db.expire_all()
    assert (
        not db.scalars(select(TechnicianProfile).where(TechnicianProfile.membership_id == mid))
        .one()
        .is_active
    )


def test_last_admin_cannot_be_demoted_or_disabled(
    client: TestClient, db: Session, world: World, admin_a: dict[str, str]
) -> None:
    mid = db.scalars(
        select(OrganizationMembership.id).where(OrganizationMembership.user_id == world.admin_a.id)
    ).one()
    for patch in ({"role": "DISPATCHER"}, {"is_active": False}):
        resp = client.patch(f"{A}/members/{mid}", headers=admin_a, json=patch)
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == "LAST_ADMIN"

    # With a second admin, demoting the first one is allowed.
    other = db.scalars(
        select(OrganizationMembership.id).where(
            OrganizationMembership.user_id == world.dispatcher_a.id
        )
    ).one()
    assert (
        client.patch(f"{A}/members/{other}", headers=admin_a, json={"role": "ADMIN"}).status_code
        == 200
    )
    assert (
        client.patch(f"{A}/members/{mid}", headers=admin_a, json={"role": "DISPATCHER"}).status_code
        == 200
    )


def test_member_of_other_org_is_404(
    client: TestClient, db: Session, world: World, admin_a: dict[str, str]
) -> None:
    mid_b = db.scalars(
        select(OrganizationMembership.id).where(OrganizationMembership.user_id == world.admin_b.id)
    ).one()
    resp = client.patch(f"{A}/members/{mid_b}", headers=admin_a, json={"is_active": False})
    assert resp.status_code == 404
    assert (
        client.patch(
            f"{A}/members/{uuid.uuid4()}", headers=admin_a, json={"role": "ADMIN"}
        ).status_code
        == 404
    )


def test_skills_and_categories(
    client: TestClient, db: Session, admin_a: dict[str, str], admin_b: dict[str, str]
) -> None:
    elec = client.post(f"{A}/skills", headers=admin_a, json={"name": "Electrical"}).json()
    assert (
        client.post(f"{A}/skills", headers=admin_a, json={"name": "Electrical"}).status_code == 409
    )
    foreign = client.post(f"{A}/skills", headers=admin_b, json={"name": "Elevators"}).json()

    resp = client.post(
        f"{A}/categories",
        headers=admin_a,
        json={
            "name": "Wiring",
            "description": "Fix wiring",
            "default_duration_minutes": 90,
            "required_skill_ids": [elec["id"]],
        },
    )
    assert resp.status_code == 201
    category = resp.json()
    assert category["required_skill_ids"] == [elec["id"]]

    # A skill of another organization cannot be attached (404, nothing changes).
    resp = client.post(
        f"{A}/categories",
        headers=admin_a,
        json={
            "name": "Lifts",
            "default_duration_minutes": 60,
            "required_skill_ids": [foreign["id"]],
        },
    )
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "SKILL_NOT_FOUND"

    # Deactivate: stays listed (history) but inactive.
    resp = client.patch(
        f"{A}/categories/{category['id']}", headers=admin_a, json={"is_active": False}
    )
    assert resp.status_code == 200 and resp.json()["is_active"] is False
    [event] = _events(db, "category.updated")
    assert event.before is not None and event.after is not None
    assert (event.before["is_active"], event.after["is_active"]) == (True, False)
    assert client.get(f"{A}/categories", headers=admin_a).json()["total"] == 1
    assert client.get(f"{A}/categories", headers=admin_b).json()["total"] == 0
    assert (
        client.patch(
            f"{A}/categories/{category['id']}", headers=admin_b, json={"name": "Stolen"}
        ).status_code
        == 404
    )


def test_category_duration_bounds(client: TestClient, admin_a: dict[str, str]) -> None:
    for minutes in (0, 29, 1441):
        resp = client.post(
            f"{A}/categories",
            headers=admin_a,
            json={"name": f"C{minutes}", "default_duration_minutes": minutes},
        )
        assert resp.status_code == 422


def test_technician_skills_and_profile(
    client: TestClient, db: Session, admin_a: dict[str, str], admin_b: dict[str, str]
) -> None:
    techs = client.get(f"{A}/technicians", headers=admin_a).json()
    assert techs["total"] == 1
    tech_id = techs["items"][0]["id"]
    skill = client.post(f"{A}/skills", headers=admin_a, json={"name": "HVAC"}).json()

    resp = client.put(
        f"{A}/technicians/{tech_id}/skills",
        headers=admin_a,
        json={"skill_ids": [skill["id"], skill["id"]]},
    )
    assert resp.status_code == 200
    assert resp.json()["skill_ids"] == [skill["id"]]

    resp = client.patch(
        f"{A}/technicians/{tech_id}",
        headers=admin_a,
        json={"is_active": False, "notes": "On leave"},
    )
    assert resp.status_code == 200 and resp.json()["is_active"] is False
    assert len(_events(db, "technician.skills_set")) == 1
    assert len(_events(db, "technician.updated")) == 1
    assert (
        client.put(
            f"{A}/technicians/{tech_id}/skills", headers=admin_b, json={"skill_ids": []}
        ).status_code
        == 404
    )


def test_two_admins_demoting_each_other_concurrently_leave_one_admin(
    client: TestClient, db: Session, world: World, admin_a: dict[str, str]
) -> None:
    """Row locks in PostgreSQL serialize the two requests; one of them gets LAST_ADMIN."""
    from concurrent.futures import ThreadPoolExecutor

    from app.main import app
    from tests.conftest import TEST_CLIENT_IP

    mid_first = db.scalars(
        select(OrganizationMembership.id).where(OrganizationMembership.user_id == world.admin_a.id)
    ).one()
    mid_second = db.scalars(
        select(OrganizationMembership.id).where(
            OrganizationMembership.user_id == world.dispatcher_a.id
        )
    ).one()
    client.patch(f"{A}/members/{mid_second}", headers=admin_a, json={"role": "ADMIN"})
    second = headers(login_token(client, "dispatcher.a@test.local"), world.org_a.id)

    def demote(args: tuple[dict[str, str], uuid.UUID]) -> int:
        hdrs, target = args
        with TestClient(app, client=(TEST_CLIENT_IP, 50002)) as c:
            return c.patch(
                f"{A}/members/{target}", headers=hdrs, json={"role": "CUSTOMER"}
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(pool.map(demote, [(admin_a, mid_second), (second, mid_first)]))

    db.expire_all()
    admins = db.scalars(
        select(OrganizationMembership.id).where(
            OrganizationMembership.organization_id == world.org_a.id,
            OrganizationMembership.role == "ADMIN",
            OrganizationMembership.is_active.is_(True),
        )
    ).all()
    assert len(admins) == 1
    # The winner demotes the other admin; the loser is either refused as LAST_ADMIN or,
    # having just lost the ADMIN role, is no longer allowed to use admin endpoints.
    assert codes[0] == 200 and codes[1] in (403, 409)
