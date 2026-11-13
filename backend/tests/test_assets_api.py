"""Properties and assets API (ASSET-01..05)."""

from datetime import date, timedelta

from sqlalchemy import select

from app.models import AssetServiceHistory, AuditEvent, MaintenancePlan
from tests.factories import make_assignment, membership_of
from tests.request_env import FINAL_NOTE, Env


def _asset_body(env: Env, **overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "property_id": str(env.property_a.id),
        "code": "GEN-100",
        "name": "Diesel generator",
        "asset_type": "Power",
        "serial_number": "SN-777",
        "installed_on": "2024-05-01",
    }
    body.update(overrides)
    return body


# --- properties --------------------------------------------------------------------------


def test_staff_create_and_edit_properties_with_audit(env: Env) -> None:
    owner = membership_of(env.db, env.w.org_a, env.w.customer_a)
    resp = env.post(
        "/properties",
        env.dispatcher,
        {
            "name": "  New depot ",
            "address": "3 Manas Ave",
            "access_instructions": "Gate code 1234",
            "customer_membership_id": str(owner.id),
        },
    )
    assert resp.status_code == 201, resp.text
    prop = resp.json()
    assert prop["name"] == "New depot"

    resp = env.patch(f"/properties/{prop['id']}", env.admin, {"is_active": False})
    assert resp.status_code == 200 and resp.json()["is_active"] is False
    actions = env.db.scalars(
        select(AuditEvent.action).where(AuditEvent.object_id == prop["id"])
    ).all()
    assert sorted(actions) == ["property.created", "property.updated"]


def test_property_owner_must_be_a_customer_of_this_org(env: Env) -> None:
    dispatcher_membership = membership_of(env.db, env.w.org_a, env.w.dispatcher_a)
    foreign_membership = membership_of(env.db, env.w.org_b, env.w.multi)
    body = {"name": "Site", "address": "Somewhere 1"}
    resp = env.post(
        "/properties",
        env.dispatcher,
        {**body, "customer_membership_id": str(dispatcher_membership.id)},
    )
    assert resp.status_code == 422 and resp.json()["error"]["code"] == "NOT_A_CUSTOMER"
    resp = env.post(
        "/properties",
        env.dispatcher,
        {**body, "customer_membership_id": str(foreign_membership.id)},
    )
    assert resp.status_code == 404


def test_property_roles_and_visibility(env: Env) -> None:
    body = {"name": "Site", "address": "Somewhere 1"}
    assert env.post("/properties", env.customer, body).status_code == 403
    assert env.post("/properties", env.technician, body).status_code == 403
    assert env.get("/properties", env.technician).status_code == 403

    names = [p["name"] for p in env.get("/properties", env.customer).json()["items"]]
    assert names == ["Office A"]
    assert env.get(f"/properties/{env.property_a2.id}", env.customer).status_code == 404
    assert env.get(f"/properties/{env.property_b.id}", env.dispatcher).status_code == 404
    assert env.get("/properties", env.dispatcher).json()["total"] == 2
    resp = env.patch(f"/properties/{env.property_b.id}", env.admin, {"name": "Stolen"})
    assert resp.status_code == 404


# --- assets ------------------------------------------------------------------------------


def test_create_asset_and_code_uniqueness_per_org(env: Env) -> None:
    resp = env.post("/assets", env.dispatcher, _asset_body(env))
    assert resp.status_code == 201, resp.text
    assert resp.json()["status"] == "ACTIVE"

    resp = env.post("/assets", env.admin, _asset_body(env, name="Second generator"))
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "ASSET_CODE_TAKEN"
    # Org B already has AC-001 and org A too: codes are unique per org, not globally.
    assert env.asset_a.code == env.asset_b.code
    # Another org's property is not found.
    resp = env.post(
        "/assets", env.admin, _asset_body(env, code="X-1", property_id=str(env.property_b.id))
    )
    assert resp.status_code == 404
    resp = env.post("/assets", env.admin, _asset_body(env, code="X-2", status="RETIRED"))
    assert resp.status_code == 422
    resp = env.post("/assets", env.admin, _asset_body(env, code="bad code!"))
    assert resp.status_code == 422


def test_asset_roles(env: Env) -> None:
    assert env.post("/assets", env.customer, _asset_body(env)).status_code == 403
    assert env.post("/assets", env.technician, _asset_body(env)).status_code == 403
    assert env.get("/assets", env.technician).status_code == 403
    resp = env.patch(f"/assets/{env.asset_a.id}", env.customer, {"name": "Mine now"})
    assert resp.status_code == 403
    # Customer reads only assets on own properties.
    codes = [a["code"] for a in env.get("/assets", env.customer).json()["items"]]
    assert codes == ["AC-001"]
    assert env.get(f"/assets/{env.asset_a2.id}", env.customer).status_code == 404
    assert env.get(f"/assets/{env.asset_b.id}", env.admin).status_code == 404


def test_status_changes_are_recorded_and_retired_is_final(env: Env) -> None:
    url = f"/assets/{env.asset_a.id}"
    resp = env.patch(url, env.dispatcher, {"status": "OUT_OF_SERVICE", "status_reason": "Leaking"})
    assert resp.status_code == 200 and resp.json()["status"] == "OUT_OF_SERVICE"
    assert env.patch(url, env.dispatcher, {"status": "ACTIVE"}).status_code == 200
    assert env.patch(url, env.dispatcher, {"status": "RETIRED"}).status_code == 200
    resp = env.patch(url, env.admin, {"status": "ACTIVE"})
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "ASSET_RETIRED"
    assert env.patch(url, env.admin, {"status": None}).status_code == 422

    history = env.get(f"{url}/history", env.dispatcher).json()["items"]
    status_events = [h["summary"] for h in history if h["event_type"] == "STATUS_CHANGED"]
    assert status_events == [
        "Status ACTIVE -> RETIRED",
        "Status OUT_OF_SERVICE -> ACTIVE",
        "Status ACTIVE -> OUT_OF_SERVICE: Leaking",
    ]


def test_code_change_conflict(env: Env) -> None:
    resp = env.patch(f"/assets/{env.asset_a.id}", env.admin, {"code": "BOILER-2"})
    assert resp.status_code == 409
    resp = env.patch(f"/assets/{env.asset_a.id}", env.admin, {"code": "AC-001-NEW"})
    assert resp.status_code == 200 and resp.json()["code"] == "AC-001-NEW"


def test_asset_page_shows_open_work_last_service_and_next_plan(env: Env) -> None:
    open_req = env.request("TRIAGED", title="Noise from compressor", asset=env.asset_a)
    done = env.request("IN_PROGRESS", title="Annual cleaning", asset=env.asset_a)
    make_assignment(env.db, done, env.tech_a, env.w.dispatcher_a, status="IN_PROGRESS")
    env.work_photo(done.id)  # LIFE-05
    assert env.move(done.id, env.technician, "COMPLETED", note=FINAL_NOTE).status_code == 200
    today = date.today()
    env.db.add(
        MaintenancePlan(
            organization_id=env.w.org_a.id,
            asset_id=env.asset_a.id,
            category_id=env.category_a.id,
            title="Filter change",
            description="Replace the air filters",
            priority="NORMAL",
            first_date=today + timedelta(days=10),
            frequency="MONTHLY",
            created_by_user_id=env.w.admin_a.id,
        )
    )
    env.db.commit()

    page = env.get(f"/assets/{env.asset_a.id}", env.dispatcher).json()
    assert [r["id"] for r in page["open_requests"]] == [str(open_req.id)]
    assert page["last_completed"]["id"] == str(done.id)
    assert page["next_planned"]["title"] == "Filter change"
    assert page["next_planned"]["date"] == (today + timedelta(days=10)).isoformat()
    assert page["property"]["name"] == "Office A"

    history = env.get(f"/assets/{env.asset_a.id}/history", env.customer).json()["items"]
    assert history[0]["event_type"] == "REQUEST_COMPLETED"
    assert history[0]["request_title"] == "Annual cleaning"
    assert history[0]["actor_name"] == "tech.a"


def test_customer_does_not_see_other_customers_requests_in_asset_history(env: Env) -> None:
    from tests.factories import make_request

    shared_site_asset = env.asset_a
    # A request of customer 2 on asset A (staff could create such data in phase 7 seeding).
    other = make_request(
        env.db,
        env.w.org_a,
        env.customer2_a,
        env.property_a,
        env.category_a,
        title="Customer two request",
        asset=shared_site_asset,
    )
    env.db.add(
        AssetServiceHistory(
            organization_id=env.w.org_a.id,
            asset_id=shared_site_asset.id,
            request_id=other.id,
            event_type="REQUEST_SUBMITTED",
            summary="Customer two request",
            occurred_at=other.created_at,
        )
    )
    env.db.commit()
    customer_items = env.get(f"/assets/{shared_site_asset.id}/history", env.customer).json()
    assert all(i["request_id"] != str(other.id) for i in customer_items["items"])
    staff_items = env.get(f"/assets/{shared_site_asset.id}/history", env.dispatcher).json()
    assert any(i["request_id"] == str(other.id) for i in staff_items["items"])
    page = env.get(f"/assets/{shared_site_asset.id}", env.customer).json()
    assert all(r["id"] != str(other.id) for r in page["open_requests"])
