"""Concurrent write-off of the last units (INV-04, INV-05, SEC-07).

Two technicians work on two different requests, so the request row locks do not
serialize them: the only thing that decides is the conditional
`UPDATE inventory_items SET on_hand = on_hand - :q WHERE ... AND on_hand >= :q`.
"""

import uuid

from sqlalchemy import func, select

from app.models import InventoryItem, MaterialUsage
from tests.factories import make_assignment
from tests.parallel import error_code, post_in_parallel
from tests.request_env import Env


def _item(env: Env, code: str, on_hand: int) -> str:
    resp = env.post(
        "/inventory/items",
        env.admin,
        {
            "code": code,
            "name": f"Filter {code}",
            "unit": "pcs",
            "unit_price_tyiyn": 50000,
            "initial_quantity": on_hand,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _state(env: Env, item_id: str) -> tuple[int, int]:
    env.db.expire_all()
    on_hand = env.db.scalar(select(InventoryItem.on_hand).where(InventoryItem.id == item_id))
    usages = env.db.scalar(
        select(func.count()).select_from(MaterialUsage).where(MaterialUsage.item_id == item_id)
    )
    return on_hand or 0, usages or 0


def _body(item_id: str, quantity: int, command: str | None = None) -> dict:
    return {
        "item_id": item_id,
        "quantity": quantity,
        "client_command_id": command or str(uuid.uuid4()),
    }


def test_two_technicians_take_the_last_units_exactly_one_succeeds(env: Env) -> None:
    for attempt in range(5):  # repeat: each round is a fresh race
        item_id = _item(env, f"F-{attempt}", on_hand=2)
        first = env.request("IN_PROGRESS", title=f"Replace filter A{attempt}")
        second = env.request("IN_PROGRESS", title=f"Replace filter B{attempt}")
        make_assignment(env.db, first, env.tech_a, env.w.dispatcher_a, status="IN_PROGRESS")
        make_assignment(env.db, second, env.tech2_a, env.w.dispatcher_a, status="IN_PROGRESS")

        results = post_in_parallel(
            [
                (f"/requests/{first.id}/materials", env.technician, _body(item_id, 2)),
                (
                    f"/requests/{second.id}/materials",
                    env.h(env.technician2_a),
                    _body(item_id, 2),
                ),
            ]
        )
        assert sorted(r["status"] for r in results) == [201, 409], results
        loser = next(r for r in results if r["status"] == 409)
        assert error_code(loser) == "INSUFFICIENT_STOCK"
        # Stock is exactly used up and only the winner has a usage row.
        assert _state(env, item_id) == (0, 1)


def test_parallel_replays_of_one_command_write_off_once(env: Env) -> None:
    """An offline client resends the same command twice at once (API-04)."""
    item_id = _item(env, "F-REPLAY", on_hand=5)
    req = env.request("IN_PROGRESS", title="Replace filter replay")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="IN_PROGRESS")
    body = _body(item_id, 2, command=str(uuid.uuid4()))
    path = f"/requests/{req.id}/materials"
    results = post_in_parallel([(path, env.technician, body), (path, env.technician, body)])
    assert [r["status"] for r in results] == [201, 201], results
    assert results[0]["body"]["id"] == results[1]["body"]["id"]
    assert _state(env, item_id) == (3, 1)
