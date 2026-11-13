"""Maintenance plan API (PM-01, PM-04, PM-05): staff only, org isolation, validation,
disable/retire rules, generation through the API (with idempotency) and visibility of
generated requests for the owner of the site."""

import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models import AssetServiceHistory, AuditEvent
from tests.factories import make_asset, make_category, make_property
from tests.request_env import Env

BISHKEK = ZoneInfo("Asia/Bishkek")


def today() -> date:
    return datetime.now(BISHKEK).date()


def plan_body(env: Env, **extra: object) -> dict[str, object]:
    body: dict[str, object] = {
        "asset_id": str(env.asset_a.id),
        "category_id": str(env.category_a.id),
        "title": "Monthly filter service",
        "description": "Clean the filters and check the drain line.",
        "priority": "LOW",
        "first_date": "2026-10-05",
        "frequency": "WEEKLY",
    }
    body.update(extra)
    return body


def create(env: Env, **extra: object) -> dict[str, object]:
    resp = env.post("/maintenance-plans", env.dispatcher, plan_body(env, **extra))
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_dispatcher_creates_plan_with_audit_and_asset_history(env: Env) -> None:
    start = today() + timedelta(days=3)
    plan = create(env, first_date=start.isoformat(), frequency="MONTHLY")
    assert plan["asset_code"] == "AC-001"
    assert plan["category_name"] == "Plumbing"
    assert plan["frequency"] == "MONTHLY" and plan["priority"] == "LOW"
    assert plan["is_active"] is True
    assert plan["next_occurrence"] == start.isoformat()
    assert plan["generated_count"] == 0 and plan["last_occurrence_date"] is None

    audit = env.db.scalars(select(AuditEvent).where(AuditEvent.action == "pm_plan.created")).one()
    assert audit.object_id == plan["id"]
    assert audit.actor_user_id == env.w.dispatcher_a.id
    assert audit.organization_id == env.w.org_a.id
    history = env.db.scalars(
        select(AssetServiceHistory.event_type).where(AssetServiceHistory.asset_id == env.asset_a.id)
    ).all()
    assert "PM_PLAN_CREATED" in history


def test_admin_can_create_and_list_with_filters_and_pages(env: Env) -> None:
    for n in range(3):
        resp = env.post("/maintenance-plans", env.admin, plan_body(env, title=f"Plan number {n}"))
        assert resp.status_code == 201, resp.text
    create(env, asset_id=str(env.asset_a2.id), title="Boiler service")

    page = env.get("/maintenance-plans", env.dispatcher, limit=2, offset=0).json()
    assert (page["total"], len(page["items"]), page["limit"]) == (4, 2, 2)
    second = env.get("/maintenance-plans", env.dispatcher, limit=2, offset=2).json()
    titles = [p["title"] for p in page["items"] + second["items"]]
    assert titles == sorted(titles)  # stable order across pages
    only_a2 = env.get("/maintenance-plans", env.dispatcher, asset_id=str(env.asset_a2.id))
    assert [p["title"] for p in only_a2.json()["items"]] == ["Boiler service"]


def test_validation_and_asset_rules(env: Env) -> None:
    short = env.post("/maintenance-plans", env.dispatcher, plan_body(env, description="short"))
    assert short.status_code == 422
    bad_freq = env.post("/maintenance-plans", env.dispatcher, plan_body(env, frequency="DAILY"))
    assert bad_freq.status_code == 422

    env.asset_a.status = "RETIRED"
    env.asset_a2.status = "OUT_OF_SERVICE"
    env.db.commit()
    retired = env.post("/maintenance-plans", env.dispatcher, plan_body(env))
    assert retired.status_code == 409
    assert retired.json()["error"]["code"] == "ASSET_RETIRED"
    broken = env.post(
        "/maintenance-plans", env.dispatcher, plan_body(env, asset_id=str(env.asset_a2.id))
    )
    assert broken.status_code == 409
    assert broken.json()["error"]["code"] == "ASSET_NOT_ACTIVE"


def test_inactive_category_and_foreign_ids(env: Env) -> None:
    old = make_category(env.db, env.w.org_a, "Old service", active=False)
    inactive = env.post(
        "/maintenance-plans", env.dispatcher, plan_body(env, category_id=str(old.id))
    )
    assert inactive.status_code == 422
    assert inactive.json()["error"]["code"] == "CATEGORY_INACTIVE"

    foreign_asset = env.post(
        "/maintenance-plans", env.dispatcher, plan_body(env, asset_id=str(env.asset_b.id))
    )
    assert foreign_asset.status_code == 404
    assert foreign_asset.json()["error"]["code"] == "ASSET_NOT_FOUND"
    foreign_category = env.post(
        "/maintenance-plans",
        env.dispatcher,
        plan_body(env, category_id=str(env.category_b.id)),
    )
    assert foreign_category.status_code == 404


def test_customers_and_technicians_are_forbidden(env: Env) -> None:
    plan = create(env)
    for hdrs in (env.customer, env.technician):
        assert env.get("/maintenance-plans", hdrs).status_code == 403
        assert env.get(f"/maintenance-plans/{plan['id']}", hdrs).status_code == 403
        assert env.post("/maintenance-plans", hdrs, plan_body(env)).status_code == 403
        assert env.post("/maintenance-plans/generate", hdrs, {}).status_code == 403
        assert (
            env.patch(f"/maintenance-plans/{plan['id']}", hdrs, {"is_active": False}).status_code
            == 403
        )


def test_other_organization_cannot_see_or_change_a_plan(env: Env) -> None:
    plan = create(env)
    admin_b = env.h(env.w.admin_b, env.w.org_b)
    assert env.get(f"/maintenance-plans/{plan['id']}", admin_b).status_code == 404
    assert env.get(f"/maintenance-plans/{plan['id']}/requests", admin_b).status_code == 404
    resp = env.patch(f"/maintenance-plans/{plan['id']}", admin_b, {"is_active": False})
    assert resp.status_code == 404
    assert env.get("/maintenance-plans", admin_b).json()["total"] == 0
    # Generation in org B does not touch org A's plan.
    result = env.post("/maintenance-plans/generate", admin_b, {"as_of": "2026-11-02"}).json()
    assert (result["plans_checked"], result["created"]) == (0, 0)
    assert (
        env.get(f"/maintenance-plans/{plan['id']}", env.dispatcher).json()["generated_count"] == 0
    )


def test_disable_stops_generation_and_keeps_history(env: Env) -> None:
    plan = create(env)
    first = env.post("/maintenance-plans/generate", env.dispatcher, {"as_of": "2026-10-12"})
    assert first.json()["created"] == 2

    resp = env.patch(f"/maintenance-plans/{plan['id']}", env.dispatcher, {"is_active": False})
    assert resp.status_code == 200
    assert resp.json()["is_active"] is False
    assert resp.json()["next_occurrence"] is None

    later = env.post("/maintenance-plans/generate", env.dispatcher, {"as_of": "2026-11-02"})
    assert later.json()["created"] == 0
    detail = env.get(f"/maintenance-plans/{plan['id']}", env.dispatcher).json()
    assert detail["generated_count"] == 2
    assert detail["last_occurrence_date"] == "2026-10-12"
    audit = env.db.scalars(select(AuditEvent).where(AuditEvent.action == "pm_plan.updated")).one()
    assert audit.before is not None and audit.after is not None
    assert (audit.before["is_active"], audit.after["is_active"]) == (True, False)


def test_plan_of_retired_asset_cannot_be_reactivated(env: Env) -> None:
    plan = create(env)
    assert (
        env.patch(
            f"/maintenance-plans/{plan['id']}", env.dispatcher, {"is_active": False}
        ).status_code
        == 200
    )
    env.asset_a.status = "RETIRED"
    env.db.commit()
    resp = env.patch(f"/maintenance-plans/{plan['id']}", env.dispatcher, {"is_active": True})
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "ASSET_RETIRED"
    assert (
        env.patch(f"/maintenance-plans/{plan['id']}", env.dispatcher, {"title": None}).status_code
        == 422
    )


def test_generate_api_history_and_shared_lifecycle(env: Env) -> None:
    plan = create(env)
    resp = env.post("/maintenance-plans/generate", env.dispatcher, {"as_of": "2026-11-02"})
    assert resp.status_code == 200, resp.text
    assert (resp.json()["created"], resp.json()["already_existing"]) == (5, 0)

    history = env.get(f"/maintenance-plans/{plan['id']}/requests", env.dispatcher, limit=2)
    body = history.json()
    assert body["total"] == 5
    assert [r["occurrence_date"] for r in body["items"]] == ["2026-11-02", "2026-10-26"]
    assert all(r["status"] == "SUBMITTED" for r in body["items"])

    # The generated request uses the normal lifecycle (PM-04).
    req_id = body["items"][0]["id"]
    moved = env.move(req_id, env.dispatcher, "TRIAGED")
    assert moved.status_code == 200, moved.text
    audit = env.db.scalars(
        select(AuditEvent).where(
            AuditEvent.action == "request.created", AuditEvent.object_id == req_id
        )
    ).one()
    assert audit.actor_user_id == env.w.dispatcher_a.id  # API run: the caller is the actor

    again = env.post("/maintenance-plans/generate", env.dispatcher, {"as_of": "2026-11-02"})
    assert (again.json()["created"], again.json()["already_existing"]) == (0, 5)


def test_generate_idempotency_key_and_limits(env: Env) -> None:
    create(env)
    key = {"Idempotency-Key": f"pm-{uuid.uuid4()}"}
    hdrs = {**env.dispatcher, **key}
    first = env.post("/maintenance-plans/generate", hdrs, {"as_of": "2026-10-12"})
    replay = env.post("/maintenance-plans/generate", hdrs, {"as_of": "2026-10-12"})
    assert first.status_code == replay.status_code == 200
    assert replay.json() == first.json()  # the original result, nothing generated again
    assert first.json()["created"] == 2
    other = env.post("/maintenance-plans/generate", hdrs, {"as_of": "2026-11-02"})
    assert other.status_code == 409
    assert other.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"

    too_far = (today() + timedelta(days=367)).isoformat()
    resp = env.post("/maintenance-plans/generate", env.dispatcher, {"as_of": too_far})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "AS_OF_TOO_FAR"


def test_owner_of_the_site_sees_generated_requests(env: Env) -> None:
    create(env, first_date="2026-11-02")  # asset_a: property of customer_a
    site = make_property(env.db, env.w.org_a, None, name="Boiler room", address="3 Tokombaev")
    lonely = make_asset(env.db, site, "BOILER-9")
    create(env, asset_id=str(lonely.id), first_date="2026-11-02", title="Boiler check")
    result = env.post("/maintenance-plans/generate", env.dispatcher, {"as_of": "2026-11-02"})
    assert result.json()["created"] == 2

    mine = env.get("/requests", env.customer).json()
    assert [r["title"] for r in mine["items"]] == ["Monthly filter service"]
    req_id = mine["items"][0]["id"]
    assert env.get(f"/requests/{req_id}", env.customer).status_code == 200
    assert env.get(f"/requests/{req_id}", env.customer2).status_code == 404
    assert env.get("/requests", env.customer2).json()["total"] == 0
    # Staff see both, including the request without an owner.
    assert env.get("/requests", env.dispatcher).json()["total"] == 2
