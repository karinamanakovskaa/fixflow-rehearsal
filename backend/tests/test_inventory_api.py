"""Inventory items, restocks and material write-off (INV-01..06)."""

import uuid
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.models import InventoryItem, InventoryRestock, MaterialUsage, ServiceRequest
from tests.factories import make_assignment
from tests.request_env import Env


def _code(resp: Any) -> str:
    return resp.json()["error"]["code"]


def _item(
    env: Env, code: str = "PIPE-15", *, on_hand: int = 10, price: int = 2550, threshold: int = 2
) -> dict:
    resp = env.post(
        "/inventory/items",
        env.admin,
        {
            "code": code,
            "name": f"Item {code}",
            "unit": "pcs",
            "unit_price_tyiyn": price,
            "reorder_threshold": threshold,
            "initial_quantity": on_hand,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _in_progress(env: Env, title: str = "Air conditioner leaks") -> ServiceRequest:
    req = env.request("IN_PROGRESS", title=title)
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="IN_PROGRESS")
    return req


def _use(
    env: Env,
    req: ServiceRequest,
    item: dict,
    quantity: int,
    *,
    command: str | None = None,
    hdrs: dict[str, str] | None = None,
) -> Any:
    body = {
        "item_id": item["id"],
        "quantity": quantity,
        "client_command_id": command or str(uuid.uuid4()),
    }
    return env.post(f"/requests/{req.id}/materials", hdrs or env.technician, body)


def _on_hand(env: Env, item: dict) -> int:
    env.db.expire_all()
    stored = env.db.get(InventoryItem, uuid.UUID(item["id"]))
    assert stored is not None
    return stored.on_hand


def _usages(env: Env, item: dict) -> int:
    return (
        env.db.scalar(
            select(func.count())
            .select_from(MaterialUsage)
            .where(MaterialUsage.item_id == uuid.UUID(item["id"]))
        )
        or 0
    )


# --- INV-01: items --------------------------------------------------------------------------


def test_admin_creates_items_with_unique_codes(env: Env) -> None:
    item = _item(env, on_hand=5)
    assert (item["on_hand"], item["unit_price_display"]) == (5, "25,50 KGS")
    dup = env.post(
        "/inventory/items",
        env.admin,
        {"code": "PIPE-15", "name": "Other", "unit": "pcs", "unit_price_tyiyn": 1},
    )
    assert (dup.status_code, _code(dup)) == (409, "ITEM_CODE_TAKEN")
    # Codes are unique per organization, not globally.
    other_org = env.post(
        "/inventory/items",
        env.h(env.w.admin_b, env.w.org_b),
        {"code": "PIPE-15", "name": "Pipe", "unit": "pcs", "unit_price_tyiyn": 1},
    )
    assert other_org.status_code == 201
    # The initial quantity is a restock with a reason.
    [restock] = env.db.scalars(
        select(InventoryRestock).where(InventoryRestock.item_id == uuid.UUID(item["id"]))
    ).all()
    assert (restock.quantity, restock.reason) == (5, "Initial stock")


def test_roles_for_inventory(env: Env) -> None:
    item = _item(env)
    body = {"code": "X-1", "name": "X", "unit": "pcs", "unit_price_tyiyn": 1}
    assert env.post("/inventory/items", env.dispatcher, body).status_code == 403
    assert env.post("/inventory/items", env.technician, body).status_code == 403
    assert env.get("/inventory/items", env.dispatcher).status_code == 200
    assert env.get("/inventory/items", env.technician).status_code == 200
    assert env.get("/inventory/items", env.customer).status_code == 403
    restock = {"quantity": 1, "reason": "Delivery"}
    path = f"/inventory/items/{item['id']}/restocks"
    assert env.post(path, env.dispatcher, restock).status_code == 403


def test_stock_level_is_not_editable_directly(env: Env) -> None:
    item = _item(env)
    resp = env.patch(f"/inventory/items/{item['id']}", env.admin, {"on_hand": 999})
    assert resp.status_code == 422
    assert _on_hand(env, item) == 10


def test_another_orgs_items_are_not_accessible(env: Env) -> None:
    item = _item(env)
    admin_b = env.h(env.w.admin_b, env.w.org_b)
    assert env.get(f"/inventory/items/{item['id']}", admin_b).status_code == 404
    restock = {"quantity": 1, "reason": "Delivery"}
    assert env.post(f"/inventory/items/{item['id']}/restocks", admin_b, restock).status_code == 404
    assert env.get("/inventory/items", admin_b).json()["total"] == 0


# --- INV-02: restock -------------------------------------------------------------------


def test_restock_records_quantity_reason_author_and_time(env: Env) -> None:
    item = _item(env, on_hand=1)
    resp = env.post(
        f"/inventory/items/{item['id']}/restocks", env.admin, {"quantity": 4, "reason": "Delivery"}
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert (data["quantity"], data["reason"], data["on_hand_after"]) == (4, "Delivery", 5)
    assert data["created_by_user_id"] == str(env.w.admin_a.id) and data["created_at"]
    listed = env.get(f"/inventory/items/{item['id']}/restocks", env.dispatcher).json()
    assert [r["reason"] for r in listed["items"]] == ["Delivery", "Initial stock"]


@pytest.mark.parametrize(
    "body",
    [{"quantity": 0, "reason": "Delivery"}, {"quantity": -3, "reason": "Fix"}, {"quantity": 2}],
)
def test_restock_needs_positive_quantity_and_reason(env: Env, body: dict) -> None:
    item = _item(env)
    resp = env.post(f"/inventory/items/{item['id']}/restocks", env.admin, body)
    assert resp.status_code == 422
    assert _on_hand(env, item) == 10


def test_database_never_allows_negative_stock(env: Env) -> None:
    item = _item(env)
    with pytest.raises(IntegrityError):
        env.db.execute(
            text("UPDATE inventory_items SET on_hand = -1 WHERE id = :id"), {"id": item["id"]}
        )
    env.db.rollback()


# --- INV-06: low stock -----------------------------------------------------------------


def test_low_stock_list_shows_items_at_or_below_threshold(env: Env) -> None:
    _item(env, "LOW", on_hand=1, threshold=2)
    _item(env, "EDGE", on_hand=2, threshold=2)
    _item(env, "OK", on_hand=3, threshold=2)
    low = env.get("/inventory/items", env.dispatcher, low_stock="true").json()
    assert [i["code"] for i in low["items"]] == ["EDGE", "LOW"]
    assert all(i["is_low_stock"] for i in low["items"])


# --- INV-03/04/05: write-off -------------------------------------------------------------


def test_write_off_reduces_stock_and_snapshots_the_price(env: Env) -> None:
    item = _item(env, on_hand=10, price=2550)
    req = _in_progress(env)
    resp = _use(env, req, item, 3)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert (data["quantity"], data["unit_price_tyiyn"], data["total_tyiyn"]) == (3, 2550, 7650)
    assert (data["on_hand_after"], data["total_display"]) == (7, "76,50 KGS")
    assert _on_hand(env, item) == 7

    # A later price change does not touch the recorded usage.
    assert (
        env.patch(
            f"/inventory/items/{item['id']}", env.admin, {"unit_price_tyiyn": 9999}
        ).status_code
        == 200
    )
    used = env.get(f"/requests/{req.id}/materials", env.customer).json()["items"]
    assert [(u["unit_price_tyiyn"], u["total_tyiyn"]) for u in used] == [(2550, 7650)]
    timeline = env.get(f"/requests/{req.id}", env.customer).json()["timeline"]
    assert any(e["kind"] == "MATERIAL_USED" for e in timeline)


@pytest.mark.parametrize("status", ["SCHEDULED", "ACCEPTED", "BLOCKED", "COMPLETED"])
def test_write_off_only_while_in_progress(env: Env, status: str) -> None:
    item = _item(env)
    req = env.request(status)
    assignment_status = "COMPLETED" if status == "COMPLETED" else status
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status=assignment_status)
    resp = _use(env, req, item, 1)
    assert (resp.status_code, _code(resp)) == (409, "REQUEST_NOT_IN_PROGRESS")
    assert (_on_hand(env, item), _usages(env, item)) == (10, 0)


def test_write_off_only_by_the_assigned_technician(env: Env) -> None:
    item = _item(env)
    req = _in_progress(env)
    other_tech = env.h(env.technician2_a)
    assert _use(env, req, item, 1, hdrs=other_tech).status_code == 404  # not their job
    assert _use(env, req, item, 1, hdrs=env.dispatcher).status_code == 403
    assert _use(env, req, item, 1, hdrs=env.customer).status_code == 403
    assert (_on_hand(env, item), _usages(env, item)) == (10, 0)


def test_not_enough_stock_is_a_conflict_without_changes(env: Env) -> None:
    item = _item(env, on_hand=1)
    req = _in_progress(env)
    resp = _use(env, req, item, 2)
    assert (resp.status_code, _code(resp)) == (409, "INSUFFICIENT_STOCK")
    assert resp.json()["error"]["details"] == {"requested": 2, "on_hand": 1}
    assert (_on_hand(env, item), _usages(env, item)) == (1, 0)


@pytest.mark.parametrize("quantity", [0, -1, 1.5])
def test_write_off_needs_a_positive_integer(env: Env, quantity: object) -> None:
    item = _item(env)
    req = _in_progress(env)
    body = {"item_id": item["id"], "quantity": quantity, "client_command_id": str(uuid.uuid4())}
    assert env.post(f"/requests/{req.id}/materials", env.technician, body).status_code == 422


def test_write_off_needs_a_client_command_id(env: Env) -> None:
    item = _item(env)
    req = _in_progress(env)
    body = {"item_id": item["id"], "quantity": 1}
    assert env.post(f"/requests/{req.id}/materials", env.technician, body).status_code == 422


def test_items_of_another_org_or_inactive_cannot_be_used(env: Env) -> None:
    req = _in_progress(env)
    item_b = env.post(
        "/inventory/items",
        env.h(env.w.admin_b, env.w.org_b),
        {
            "code": "B-1",
            "name": "Fuse",
            "unit": "pcs",
            "unit_price_tyiyn": 1,
            "initial_quantity": 5,
        },
    ).json()
    resp = _use(env, req, item_b, 1)
    assert (resp.status_code, _code(resp)) == (404, "INVENTORY_ITEM_NOT_FOUND")
    item = _item(env)
    env.patch(f"/inventory/items/{item['id']}", env.admin, {"is_active": False})
    assert _use(env, req, item, 1).status_code == 404
    assert _on_hand(env, item) == 10


def test_retried_write_off_does_not_reduce_stock_twice(env: Env) -> None:
    item = _item(env, on_hand=10)
    req = _in_progress(env)
    command = str(uuid.uuid4())
    first = _use(env, req, item, 4, command=command)
    again = _use(env, req, item, 4, command=command)
    assert (first.status_code, again.status_code) == (201, 201)
    assert first.json() == again.json()
    assert (_on_hand(env, item), _usages(env, item)) == (6, 1)
    changed = _use(env, req, item, 5, command=command)
    assert (changed.status_code, _code(changed)) == (409, "IDEMPOTENCY_KEY_REUSED")
    assert (_on_hand(env, item), _usages(env, item)) == (6, 1)
