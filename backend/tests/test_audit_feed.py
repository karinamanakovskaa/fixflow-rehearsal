"""Audit feed (ORG-05): admins of the org only, filters, pagination, org isolation."""

from datetime import UTC, datetime

from sqlalchemy import select

from app.models import AuditEvent
from app.services.audit import record_audit
from tests.request_env import Env


def nov(day: int, hour: int) -> datetime:
    """A UTC instant in November 2026."""
    return datetime(2026, 11, day, hour, tzinfo=UTC)


def seed_events(env: Env) -> None:
    """Five events in org A, two in org B, one without an org (unknown login)."""
    a, b = env.w.org_a.id, env.w.org_b.id
    admin, disp, admin_b = env.w.admin_a.id, env.w.dispatcher_a.id, env.w.admin_b.id
    req, cat = "service_request", "service_category"
    rows = [
        (a, admin, "member.role_changed", "membership", "m1", nov(2, 4)),
        (a, admin, "category.created", cat, "c1", nov(3, 4)),
        (a, disp, "request.triage_updated", req, "r1", nov(3, 20)),
        (a, None, "sla.escalated", req, "r1", nov(5, 4)),
        (a, admin, "category.updated", cat, "c1", nov(6, 4)),
        (b, admin_b, "category.created", cat, "cb", nov(3, 4)),
        (b, admin_b, "member.role_changed", "membership", "mb", nov(4, 4)),
        (None, None, "auth.login_failed", "user", None, nov(3, 5)),
    ]
    for org_id, actor, action, obj_type, obj_id, when in rows:
        event = record_audit(
            env.db,
            organization_id=org_id,
            actor_user_id=actor,
            action=action,
            object_type=obj_type,
            object_id=obj_id,
            before={"name": "old"},
            after={"name": "new"},
            ip="203.0.113.7",
        )
        event.created_at = when
    env.db.commit()


def feed(env: Env, hdrs: dict[str, str] | None = None, **params: object) -> dict:
    # Only events created by `seed_events` (setting up the env writes none).
    resp = env.get("/audit-events", hdrs or env.admin, **params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_admin_sees_own_org_events_newest_first(env: Env) -> None:
    seed_events(env)
    body = feed(env)
    assert body["total"] == 5
    assert [e["action"] for e in body["items"]] == [
        "category.updated",
        "sla.escalated",
        "request.triage_updated",
        "category.created",
        "member.role_changed",
    ]
    first = body["items"][0]
    assert first["actor_name"] == env.w.admin_a.full_name
    assert (first["before"], first["after"]) == ({"name": "old"}, {"name": "new"})
    assert first["ip"] == "203.0.113.7"
    assert body["items"][1]["actor_user_id"] is None  # system event (SLA scan)


def test_pagination(env: Env) -> None:
    seed_events(env)
    first = feed(env, limit=2, offset=0)
    second = feed(env, limit=2, offset=2)
    third = feed(env, limit=2, offset=4)
    assert (first["total"], first["limit"]) == (5, 2)
    ids = [e["id"] for page in (first, second, third) for e in page["items"]]
    assert len(ids) == len(set(ids)) == 5
    assert len(third["items"]) == 1
    assert env.get("/audit-events", env.admin, limit=101).status_code == 422


def test_filters(env: Env) -> None:
    seed_events(env)
    by_actor = feed(env, actor_user_id=str(env.w.dispatcher_a.id))
    assert [e["action"] for e in by_actor["items"]] == ["request.triage_updated"]
    by_action = feed(env, action="category.created")
    assert by_action["total"] == 1
    by_object = feed(env, object_type="service_request", object_id="r1")
    assert by_object["total"] == 2
    # Org-local days (UTC+6): 2026-11-03 20:00 UTC is already 2026-11-04 in Bishkek.
    nov3 = feed(env, date_from="2026-11-03", date_to="2026-11-03")
    assert [e["action"] for e in nov3["items"]] == ["category.created"]
    nov4 = feed(env, date_from="2026-11-04", date_to="2026-11-04")
    assert [e["action"] for e in nov4["items"]] == ["request.triage_updated"]
    since = feed(env, date_from="2026-11-05")
    assert since["total"] == 2
    bad = env.get("/audit-events", env.admin, date_from="2026-11-05", date_to="2026-11-01")
    assert bad.status_code == 422


def test_only_admins_can_read_the_feed(env: Env) -> None:
    for hdrs in (env.dispatcher, env.technician, env.customer):
        resp = env.get("/audit-events", hdrs)
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "FORBIDDEN_ROLE"


def test_other_organization_events_are_invisible(env: Env) -> None:
    seed_events(env)
    admin_b = env.h(env.w.admin_b, env.w.org_b)
    body = feed(env, admin_b)
    assert body["total"] == 2
    assert {e["object_id"] for e in body["items"]} == {"cb", "mb"}
    # Admin of A cannot read B's feed (not a member there): 404, not 403.
    assert env.get("/audit-events", env.h(env.w.admin_a, env.w.org_b)).status_code == 404
    # Filtering B's feed by an org A actor finds nothing.
    assert feed(env, admin_b, actor_user_id=str(env.w.admin_a.id))["total"] == 0


def test_real_admin_change_appears_in_the_feed(env: Env) -> None:
    resp = env.post(
        "/maintenance-plans",
        env.admin,
        {
            "asset_id": str(env.asset_a.id),
            "category_id": str(env.category_a.id),
            "title": "Filter service",
            "description": "Clean the filters and check the drain.",
            "first_date": "2026-12-01",
            "frequency": "MONTHLY",
        },
    )
    assert resp.status_code == 201
    body = feed(env, action="pm_plan.created")
    assert body["total"] == 1
    item = body["items"][0]
    assert item["object_id"] == resp.json()["id"]
    assert item["actor_user_id"] == str(env.w.admin_a.id)
    assert item["after"]["frequency"] == "MONTHLY"
    assert item["request_id"]  # X-Request-ID of the API call is kept
    stored = env.db.scalars(select(AuditEvent).where(AuditEvent.action == "pm_plan.created")).all()
    assert [str(e.id) for e in stored] == [item["id"]]


def test_facets_list_own_org_values_only(env: Env) -> None:
    seed_events(env)
    resp = env.get("/audit-events/facets", env.admin)
    assert resp.status_code == 200, resp.text
    # "auth.login_failed" (no org) and org B's values never appear.
    assert resp.json() == {
        "actions": [
            "category.created",
            "category.updated",
            "member.role_changed",
            "request.triage_updated",
            "sla.escalated",
        ],
        "object_types": ["membership", "service_category", "service_request"],
    }


def test_only_admins_can_read_facets(env: Env) -> None:
    for hdrs in (env.dispatcher, env.technician, env.customer):
        assert env.get("/audit-events/facets", hdrs).status_code == 403
