"""Service requests API: create (REQ-01/02, ASSET-03), visibility (REQ-06), lists (REQ-04),
triage (REQ-03), details with allowed actions and timeline (REQ-05, COMM-07, LIFE-09)."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models import AuditEvent, RequestStatusHistory, ServiceRequest
from tests.factories import make_assignment, make_category, make_request
from tests.request_env import FINAL_NOTE, Env


def _body(env: Env, **overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "title": "Kitchen sink is blocked",
        "description": "Water does not drain from the kitchen sink since this morning.",
        "category_id": str(env.category_a.id),
        "property_id": str(env.property_a.id),
        "asset_id": str(env.asset_a.id),
        "priority": "HIGH",
    }
    body.update(overrides)
    return body


# --- create ------------------------------------------------------------------------------


def test_customer_creates_request_with_history_and_audit(env: Env) -> None:
    start = datetime(2030, 3, 1, 9, tzinfo=UTC)
    resp = env.post(
        "/requests",
        env.customer,
        _body(
            env,
            preferred_start_at=start.isoformat(),
            preferred_end_at=(start + timedelta(hours=3)).isoformat(),
        ),
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["status"] == "SUBMITTED"
    assert data["priority"] == "HIGH"
    assert data["author"]["name"] == "customer.a"
    assert data["asset"]["code"] == "AC-001"
    assert data["timeline"][0]["kind"] == "CREATED"

    env.db.expire_all()
    req = env.db.get(ServiceRequest, uuid.UUID(data["id"]))
    assert req is not None and req.organization_id == env.w.org_a.id
    history = env.db.scalars(
        select(RequestStatusHistory).where(RequestStatusHistory.request_id == req.id)
    ).all()
    assert [(h.from_status, h.to_status) for h in history] == [(None, "SUBMITTED")]
    assert env.db.scalars(
        select(AuditEvent).where(
            AuditEvent.action == "request.created", AuditEvent.object_id == str(req.id)
        )
    ).one()


def test_title_and_description_length_limits(env: Env) -> None:
    ok, bad = 201, 422
    cases = [
        ({"title": "x" * 4}, bad),
        ({"title": "x" * 5}, ok),
        ({"title": "x" * 120}, ok),
        ({"title": "x" * 121}, bad),
        ({"title": "   ab   "}, bad),  # trimmed before counting
        ({"description": "d" * 19}, bad),
        ({"description": "d" * 20}, ok),
        ({"description": "d" * 3000}, ok),
        ({"description": "d" * 3001}, bad),
        ({"priority": "URGENT"}, bad),
    ]
    for override, expected in cases:
        resp = env.post("/requests", env.customer, _body(env, **override))
        assert resp.status_code == expected, (override, resp.text[:200])


def test_preferred_window_must_be_ordered_and_timezone_aware(env: Env) -> None:
    start = datetime(2030, 3, 1, 9, tzinfo=UTC)
    resp = env.post(
        "/requests",
        env.customer,
        _body(
            env,
            preferred_start_at=start.isoformat(),
            preferred_end_at=start.isoformat(),
        ),
    )
    assert resp.status_code == 422
    resp = env.post("/requests", env.customer, _body(env, preferred_start_at="2030-03-01T09:00:00"))
    assert resp.status_code == 422


def test_foreign_property_asset_or_category_is_404(env: Env) -> None:
    cases = [
        {"property_id": str(env.property_a2.id), "asset_id": None},  # other customer's site
        {"property_id": str(env.property_b.id), "asset_id": None},  # other org's site
        {"asset_id": str(env.asset_a2.id)},  # other customer's asset
        {"asset_id": str(env.asset_b.id)},  # other org's asset
        {"asset_id": str(uuid.uuid4())},
        {"category_id": str(env.category_b.id)},  # other org's category
    ]
    for override in cases:
        resp = env.post("/requests", env.customer, _body(env, **override))
        assert resp.status_code == 404, (override, resp.text)
    assert env.db.scalar(select(ServiceRequest.id)) is None  # nothing was created


def test_asset_must_be_on_the_chosen_property(env: Env) -> None:
    from tests.factories import make_asset, make_property

    second_site = make_property(env.db, env.w.org_a, env.w.customer_a, name="Second site")
    other_asset = make_asset(env.db, second_site, "PUMP-9")
    resp = env.post("/requests", env.customer, _body(env, asset_id=str(other_asset.id)))
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "ASSET_NOT_FOUND"


def test_retired_asset_and_inactive_category_are_rejected(env: Env) -> None:
    env.asset_a.status = "RETIRED"
    env.db.commit()
    resp = env.post("/requests", env.customer, _body(env))
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "ASSET_RETIRED"

    old = make_category(env.db, env.w.org_a, "Old service", active=False)
    resp = env.post("/requests", env.customer, _body(env, asset_id=None, category_id=str(old.id)))
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "CATEGORY_INACTIVE"


def test_only_customers_create_requests(env: Env) -> None:
    for hdrs in (env.dispatcher, env.admin, env.technician):
        resp = env.post("/requests", hdrs, _body(env))
        assert resp.status_code == 403


def test_organization_cannot_be_chosen_in_the_body(env: Env) -> None:
    """REQ-06: the org comes only from X-Org-Id; extra fields cannot move a request."""
    resp = env.post("/requests", env.customer, _body(env, organization_id=str(env.w.org_b.id)))
    assert resp.status_code == 201
    env.db.expire_all()
    req = env.db.get(ServiceRequest, uuid.UUID(resp.json()["id"]))
    assert req is not None and req.organization_id == env.w.org_a.id


# --- visibility --------------------------------------------------------------------------


def test_customer_sees_only_own_requests(env: Env) -> None:
    mine = env.request(title="My boiler is broken")
    theirs = make_request(
        env.db,
        env.w.org_a,
        env.customer2_a,
        env.property_a2,
        env.category_a,
        title="Their boiler is broken",
    )
    listed = env.get("/requests", env.customer).json()
    assert [i["id"] for i in listed["items"]] == [str(mine.id)]
    assert listed["total"] == 1
    assert env.get(f"/requests/{theirs.id}", env.customer).status_code == 404
    # Staff see both.
    assert env.get("/requests", env.dispatcher).json()["total"] == 2


def test_technician_sees_only_assigned_requests(env: Env) -> None:
    assigned = env.request("SCHEDULED", title="Assigned job")
    declined = env.request("TRIAGED", title="Declined job")
    env.request("SUBMITTED", title="Unrelated job")
    make_assignment(env.db, assigned, env.tech_a, env.w.dispatcher_a)
    make_assignment(env.db, declined, env.tech_a, env.w.dispatcher_a, status="DECLINED")
    listed = env.get("/requests", env.technician).json()
    assert [i["title"] for i in listed["items"]] == ["Assigned job"]
    assert env.get(f"/requests/{declined.id}", env.technician).status_code == 404


def test_other_org_cannot_see_requests(env: Env) -> None:
    req = env.request()
    admin_b = env.h(env.w.admin_b, env.w.org_b)
    assert env.get("/requests", admin_b).json()["total"] == 0
    assert env.get(f"/requests/{req.id}", admin_b).status_code == 404


# --- list --------------------------------------------------------------------------------


def test_pagination_limits(env: Env) -> None:
    for i in range(25):
        env.request(title=f"Request number {i:02d}")
    page = env.get("/requests", env.dispatcher).json()
    assert (page["total"], page["limit"], page["offset"], len(page["items"])) == (25, 20, 0, 20)
    page = env.get("/requests", env.dispatcher, limit=10, offset=20).json()
    assert len(page["items"]) == 5
    assert env.get("/requests", env.dispatcher, limit=101).status_code == 422
    assert env.get("/requests", env.dispatcher, limit=0).status_code == 422
    assert env.get("/requests", env.dispatcher, offset=-1).status_code == 422


def test_search_by_id_title_and_address(env: Env) -> None:
    leak = env.request(title="Roof leak over hall")
    env.request(title="Broken window")
    make_request(
        env.db,
        env.w.org_a,
        env.customer2_a,
        env.property_a2,
        env.category_a,
        title="Door lock jammed",
    )

    def titles(q: str) -> list[str]:
        data = env.get("/requests", env.dispatcher, q=q).json()
        return sorted(i["title"] for i in data["items"])

    assert titles("roof") == ["Roof leak over hall"]
    assert titles("JIBEK") == ["Door lock jammed"]  # address of property A2
    assert titles(str(leak.id)) == ["Roof leak over hall"]
    assert titles(str(leak.id)[:8]) == ["Roof leak over hall"]
    assert titles("100%_") == []  # wildcards are literal


def test_filters_and_sorting(env: Env) -> None:
    low = env.request(title="Low priority job", priority="LOW")
    high = env.request("TRIAGED", title="High priority job", priority="HIGH")
    normal = env.request(title="Normal job", priority="NORMAL", asset=env.asset_a)
    make_assignment(env.db, high, env.tech_a, env.w.dispatcher_a)
    other_category = make_category(env.db, env.w.org_a, "Electrical")
    other = make_request(
        env.db,
        env.w.org_a,
        env.customer2_a,
        env.property_a2,
        other_category,
        title="Other category",
    )

    def ids(**params: object) -> list[str]:
        return [i["id"] for i in env.get("/requests", env.dispatcher, **params).json()["items"]]

    assert ids(status="TRIAGED") == [str(high.id)]
    assert set(ids(status=["TRIAGED", "SUBMITTED"])) == {
        str(low.id),
        str(high.id),
        str(normal.id),
        str(other.id),
    }
    assert ids(priority="LOW") == [str(low.id)]
    assert ids(category_id=str(other_category.id)) == [str(other.id)]
    assert ids(property_id=str(env.property_a2.id)) == [str(other.id)]
    assert ids(asset_id=str(env.asset_a.id)) == [str(normal.id)]
    assert ids(technician_id=str(env.tech_a.id)) == [str(high.id)]

    by_priority = ids(sort="-priority", property_id=str(env.property_a.id))
    assert by_priority == [str(high.id), str(normal.id), str(low.id)]
    assert ids(sort="priority", property_id=str(env.property_a.id))[0] == str(low.id)
    newest_first = ids()
    assert newest_first[0] == str(other.id)
    assert env.get("/requests", env.dispatcher, sort="title").status_code == 422

    item = env.get("/requests", env.dispatcher, status="TRIAGED").json()["items"][0]
    assert item["technician_name"] == "tech.a"
    assert item["property"]["address"] == "1 Erkindik Blvd"


# --- triage (REQ-03) ---------------------------------------------------------------------


def test_triage_changes_category_and_priority_with_reason(env: Env) -> None:
    req = env.request()
    electrical = make_category(env.db, env.w.org_a, "Electrical")
    resp = env.patch(
        f"/requests/{req.id}/triage",
        env.dispatcher,
        {"category_id": str(electrical.id), "priority": "HIGH", "reason": "Sparks, not water"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["category"]["name"] == "Electrical" and data["priority"] == "HIGH"
    triage_events = [e for e in data["timeline"] if e["kind"] == "TRIAGE_UPDATED"]
    assert triage_events[0]["details"]["after"]["reason"] == "Sparks, not water"
    # The customer does not see internal triage events.
    customer_view = env.get(f"/requests/{req.id}", env.customer).json()
    assert all(e["kind"] != "TRIAGE_UPDATED" for e in customer_view["timeline"])


def test_triage_validation_and_permissions(env: Env) -> None:
    req = env.request()
    url = f"/requests/{req.id}/triage"
    assert env.patch(url, env.dispatcher, {"priority": "HIGH"}).status_code == 422  # no reason
    assert env.patch(url, env.dispatcher, {"reason": "Nothing to change"}).status_code == 422
    resp = env.patch(url, env.dispatcher, {"priority": "NORMAL", "reason": "Same value"})
    assert resp.status_code == 422 and resp.json()["error"]["code"] == "NO_CHANGES"
    resp = env.patch(
        url, env.dispatcher, {"category_id": str(env.category_b.id), "reason": "Other org"}
    )
    assert resp.status_code == 404
    for hdrs in (env.customer, env.technician):
        assert env.patch(url, hdrs, {"priority": "HIGH", "reason": "Hurry up"}).status_code == 403
    closed = env.request("CLOSED")
    resp = env.patch(
        f"/requests/{closed.id}/triage", env.admin, {"priority": "HIGH", "reason": "Too late"}
    )
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "REQUEST_FINAL"


def test_mark_duplicate(env: Env) -> None:
    original = env.request(title="Original report")
    copy = env.request(title="Same problem again")
    url = f"/requests/{copy.id}/duplicate"
    resp = env.post(url, env.dispatcher, {"duplicate_of_id": str(original.id), "reason": "Same"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["duplicate_of"] == {"id": str(original.id), "name": "Original report"}

    # Self-link, cycles and foreign ids are refused.
    resp = env.post(url, env.dispatcher, {"duplicate_of_id": str(copy.id)})
    assert resp.status_code == 422
    resp = env.post(
        f"/requests/{original.id}/duplicate", env.dispatcher, {"duplicate_of_id": str(copy.id)}
    )
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "DUPLICATE_CYCLE"
    foreign = make_request(env.db, env.w.org_b, env.w.multi, env.property_b, env.category_b)
    resp = env.post(url, env.dispatcher, {"duplicate_of_id": str(foreign.id)})
    assert resp.status_code == 404
    assert env.post(url, env.customer, {"duplicate_of_id": str(original.id)}).status_code == 403


def test_triage_note_is_internal_and_idempotent(env: Env) -> None:
    req = env.request()
    url = f"/requests/{req.id}/triage-notes"
    command = str(uuid.uuid4())
    first = env.post(
        url, env.dispatcher, {"body": "Called the customer", "client_command_id": command}
    )
    assert first.status_code == 201, first.text
    again = env.post(
        url, env.dispatcher, {"body": "Called the customer", "client_command_id": command}
    )
    assert again.status_code == 201 and again.json()["id"] == first.json()["id"]
    changed = env.post(
        url, env.dispatcher, {"body": "Something else", "client_command_id": command}
    )
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"

    staff_view = env.get(f"/requests/{req.id}", env.dispatcher).json()
    assert [e["details"]["body"] for e in staff_view["timeline"] if e["kind"] == "NOTE"] == [
        "Called the customer"
    ]
    customer_view = env.get(f"/requests/{req.id}", env.customer).json()
    assert all(e["kind"] != "NOTE" for e in customer_view["timeline"])
    assert (
        env.post(
            url, env.customer, {"body": "Hi", "client_command_id": str(uuid.uuid4())}
        ).status_code
        == 403
    )


# --- details: allowed actions and timeline -----------------------------------------------


def _actions(data: dict) -> set[tuple[str, str | None]]:
    return {(a["action"], a["to_status"]) for a in data["allowed_actions"]}


def test_allowed_actions_depend_on_role_and_ownership(env: Env) -> None:
    req = env.request("SUBMITTED")
    customer = _actions(env.get(f"/requests/{req.id}", env.customer).json())
    assert customer == {("transition", "CANCELED"), ("add_note", None)}
    staff = _actions(env.get(f"/requests/{req.id}", env.dispatcher).json())
    assert staff == {
        ("transition", "TRIAGED"),
        ("transition", "CANCELED"),
        ("triage", None),
        ("mark_duplicate", None),
        ("add_triage_note", None),
        ("add_note", None),
    }
    cancel = next(
        a
        for a in env.get(f"/requests/{req.id}", env.dispatcher).json()["allowed_actions"]
        if a["to_status"] == "CANCELED"
    )
    assert cancel["reason_required"] is True

    scheduled = env.request("SCHEDULED")
    make_assignment(env.db, scheduled, env.tech_a, env.w.dispatcher_a)
    tech = _actions(env.get(f"/requests/{scheduled.id}", env.technician).json())
    assert tech == {("transition", "ACCEPTED"), ("transition", "TRIAGED"), ("add_note", None)}
    # SCHEDULED is never offered as a plain transition.
    staff_triaged = _actions(env.get(f"/requests/{env.request('TRIAGED').id}", env.admin).json())
    assert ("transition", "SCHEDULED") not in staff_triaged

    closed = env.request("CLOSED")
    assert _actions(env.get(f"/requests/{closed.id}", env.admin).json()) == set()


def test_every_offered_action_is_accepted_by_the_server(env: Env) -> None:
    """LIFE-09: what `allowed_actions` offers, the server accepts."""
    req = env.request("SCHEDULED")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a)
    path = ["ACCEPTED", "IN_PROGRESS", "BLOCKED", "IN_PROGRESS", "COMPLETED"]
    for target in path:
        data = env.get(f"/requests/{req.id}", env.technician).json()
        offered = {a["to_status"]: a for a in data["allowed_actions"]}
        assert target in offered, (target, offered)
        body = {}
        if offered[target]["reason_required"]:
            body["reason"] = "Needed by the rules"
        if offered[target]["note_required"]:
            body["note"] = FINAL_NOTE
        if offered[target]["photo_required"]:
            env.work_photo(req.id)
        assert env.move(req.id, env.technician, target, **body).status_code == 200


def test_timeline_lists_history_in_order(env: Env) -> None:
    created = env.post("/requests", env.customer, _body(env)).json()
    rid = created["id"]
    assert env.move(rid, env.dispatcher, "TRIAGED").status_code == 200
    env.patch(
        f"/requests/{rid}/triage", env.dispatcher, {"priority": "LOW", "reason": "Not urgent"}
    )
    assert env.move(rid, env.dispatcher, "CANCELED", reason="Customer fixed it").status_code == 200
    timeline = env.get(f"/requests/{rid}", env.dispatcher).json()["timeline"]
    assert [e["kind"] for e in timeline] == [
        "CREATED",
        "STATUS_CHANGED",
        "TRIAGE_UPDATED",
        "STATUS_CHANGED",
    ]
    assert timeline[-1]["details"]["reason"] == "Customer fixed it"
    assert timeline[0]["actor_name"] == "customer.a"
    assert [e["at"] for e in timeline] == sorted(e["at"] for e in timeline)


def test_categories_for_any_member(env: Env) -> None:
    make_category(env.db, env.w.org_a, "Retired service", active=False)
    names = [c["name"] for c in env.get("/categories", env.customer).json()["items"]]
    assert names == ["Plumbing"]
    assert (
        env.get("/categories", env.h(env.w.admin_b, env.w.org_b)).json()["items"][0]["name"]
        == "Electrical"
    )
