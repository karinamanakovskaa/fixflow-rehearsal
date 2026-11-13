"""Stored notifications (COMM-03/04): who gets what, scoping, read marks."""

import uuid
from typing import Any

from app.models import ServiceRequest, User
from tests.factories import make_assignment
from tests.request_env import FINAL_NOTE, Env
from tests.sched_env import Sched


def _types(env: Env, user: User) -> list[str]:
    resp = env.get("/notifications", env.h(user), limit=100)
    assert resp.status_code == 200, resp.text
    return sorted(n["type"] for n in resp.json()["items"])


def _items(env: Env, user: User, **params: Any) -> dict:
    resp = env.get("/notifications", env.h(user), **params)
    assert resp.status_code == 200, resp.text
    return resp.json()


# --- the hooks ----------------------------------------------------------------------------------


def test_assignment_notifies_technician_and_customer_not_the_actor(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    assert _types(env, env.w.technician_a) == ["assignment.created"]
    assert _types(env, env.w.customer_a) == ["visit.scheduled"]
    assert _types(env, env.w.dispatcher_a) == []
    item = _items(env, env.w.technician_a)["items"][0]
    assert item["request_id"] == str(req.id)
    assert item["read_at"] is None and "start_at" in item["payload"]


def test_decline_notifies_dispatchers_and_admins(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    resp = env.move(req.id, env.technician, "TRIAGED", reason="Sick today")
    assert resp.status_code == 200, resp.text
    for staff in (env.w.dispatcher_a, env.w.admin_a):
        assert "assignment.declined" in _types(env, staff)
    declined = next(
        n for n in _items(env, env.w.admin_a)["items"] if n["type"] == "assignment.declined"
    )
    assert declined["payload"]["reason"] == "Sick today"
    assert "assignment.declined" not in _types(env, env.w.technician_a)


def test_unassign_notifies_the_technician(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    resp = env.move(req.id, env.dispatcher, "TRIAGED", reason="Customer away")
    assert resp.status_code == 200
    assert _types(env, env.w.technician_a) == ["assignment.created", "assignment.unassigned"]


def test_reschedule_to_another_technician_notifies_both_and_the_customer(sched: Sched) -> None:
    env = sched.env
    req = sched.triaged()
    assert sched.assign(req, env.tech_a, "11:00", "12:00").status_code == 201
    assert sched.reschedule(req, env.tech2_a, "14:00", "15:00").status_code == 200
    assert _types(env, env.w.technician_a) == ["assignment.created", "assignment.unassigned"]
    assert _types(env, env.technician2_a) == ["assignment.rescheduled"]
    assert _types(env, env.w.customer_a) == ["visit.rescheduled", "visit.scheduled"]


def test_failed_command_creates_no_notification(sched: Sched) -> None:
    """API-05: the notification is part of the transaction that failed."""
    env = sched.env
    first, second = sched.triaged("First leaking tap"), sched.triaged("Second leaking tap")
    assert sched.assign(first, env.tech_a, "11:00", "12:00").status_code == 201
    assert sched.assign(second, env.tech_a, "11:30", "12:30").status_code == 409
    assert _types(env, env.w.technician_a) == ["assignment.created"]


def test_estimate_submit_and_decision_notify(env: Env) -> None:
    req = env.request("ACCEPTED")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="ACCEPTED")
    body = {
        "labor_minutes": 60,
        "labor_rate_tyiyn_per_hour": 100000,
        "lines": [{"description": "Valve", "quantity": 1, "unit_price_tyiyn": 5000}],
    }
    est = env.post(f"/requests/{req.id}/estimates", env.dispatcher, body).json()
    assert env.post(f"/estimates/{est['id']}/submit", env.dispatcher, {}).status_code == 200
    assert _types(env, env.w.customer_a) == ["estimate.awaiting_approval"]
    resp = env.post(f"/estimates/{est['id']}/reject", env.customer, {"reason": "Too expensive"})
    assert resp.status_code == 200, resp.text
    for user in (env.w.dispatcher_a, env.w.admin_a, env.w.technician_a):
        assert _types(env, user) == ["estimate.rejected"]
    item = _items(env, env.w.admin_a)["items"][0]
    assert item["payload"]["reason"] == "Too expensive"


def test_completion_and_rework_notify(env: Env) -> None:
    req = env.request("IN_PROGRESS")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="IN_PROGRESS")
    env.work_photo(req.id)
    assert env.move(req.id, env.technician, "COMPLETED", note=FINAL_NOTE).status_code == 200
    assert _types(env, env.w.customer_a) == ["request.completed"]
    assert "request.completed" in _types(env, env.w.dispatcher_a)
    assert env.move(req.id, env.customer, "REOPENED", reason="Still drips").status_code == 200
    assert "request.reopened" in _types(env, env.w.dispatcher_a)
    assert "request.reopened" not in _types(env, env.w.customer_a)


def test_low_stock_notifies_admins_once_per_crossing(env: Env) -> None:
    item = env.post(
        "/inventory/items",
        env.admin,
        {
            "code": "VALVE-1",
            "name": "Valve",
            "unit": "pcs",
            "unit_price_tyiyn": 5000,
            "reorder_threshold": 2,
            "initial_quantity": 5,
        },
    ).json()
    req: ServiceRequest = env.request("IN_PROGRESS")
    make_assignment(env.db, req, env.tech_a, env.w.dispatcher_a, status="IN_PROGRESS")

    def use(quantity: int) -> None:
        body = {"item_id": item["id"], "quantity": quantity, "client_command_id": str(uuid.uuid4())}
        resp = env.post(f"/requests/{req.id}/materials", env.technician, body)
        assert resp.status_code == 201, resp.text

    use(2)  # 5 -> 3: above the threshold
    assert _types(env, env.w.admin_a) == []
    use(1)  # 3 -> 2: crosses it
    assert _types(env, env.w.admin_a) == ["inventory.low_stock"]
    use(1)  # 2 -> 1: already low, no repeat
    assert _types(env, env.w.admin_a) == ["inventory.low_stock"]
    restock = env.post(
        f"/inventory/items/{item['id']}/restocks", env.admin, {"quantity": 5, "reason": "Order"}
    )
    assert restock.status_code == 201
    use(4)  # 6 -> 2: crosses again
    assert _types(env, env.w.admin_a) == ["inventory.low_stock", "inventory.low_stock"]
    assert _types(env, env.w.dispatcher_a) == []  # only admins manage stock


# --- COMM-04: scoping, read marks ---------------------------------------------------------------


def _one_notification(sched: Sched) -> str:
    env = sched.env
    assert sched.assign(sched.triaged(), env.tech_a, "11:00", "12:00").status_code == 201
    return _items(env, env.w.technician_a)["items"][0]["id"]


def test_someone_elses_notification_is_404(sched: Sched) -> None:
    env = sched.env
    notification_id = _one_notification(sched)
    # Same org, other users.
    for hdrs in (env.h(env.technician2_a), env.dispatcher, env.customer):
        resp = env.post(f"/notifications/{notification_id}/read", hdrs, {})
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "NOTIFICATION_NOT_FOUND"
    # Another org (multi is a member of B; admin of B).
    resp = env.post(f"/notifications/{notification_id}/read", env.h(env.w.admin_b, env.w.org_b), {})
    assert resp.status_code == 404
    assert env.get("/notifications", env.h(env.w.admin_b, env.w.org_b)).json()["total"] == 0
    # Still unread for its owner.
    assert _items(env, env.w.technician_a)["unread_count"] == 1


def test_notifications_are_scoped_to_the_selected_org(sched: Sched) -> None:
    env = sched.env
    _one_notification(sched)
    # `multi` is DISPATCHER in A and CUSTOMER in B; nothing for them in either org here,
    # and the technician of A sees nothing when acting in another org.
    assert env.get("/notifications", env.h(env.w.multi, env.w.org_b)).json()["total"] == 0
    assert env.get("/notifications", env.h(env.w.technician_a, env.w.org_b)).status_code == 404


def test_repeated_mark_read_is_safe(sched: Sched) -> None:
    env = sched.env
    notification_id = _one_notification(sched)
    hdrs = env.technician
    first = env.post(f"/notifications/{notification_id}/read", hdrs, {})
    second = env.post(f"/notifications/{notification_id}/read", hdrs, {})
    assert first.status_code == second.status_code == 200
    assert first.json()["read_at"] is not None
    assert first.json()["read_at"] == second.json()["read_at"]
    data = _items(env, env.w.technician_a)
    assert data["unread_count"] == 0
    assert _items(env, env.w.technician_a, unread=True)["total"] == 0


def test_read_all(sched: Sched) -> None:
    env = sched.env
    _one_notification(sched)
    second = sched.triaged("Second tap")
    assert sched.assign(second, env.tech_a, "13:00", "14:00").status_code == 201
    assert _items(env, env.w.technician_a)["unread_count"] == 2
    resp = env.post("/notifications/read-all", env.technician, {})
    assert resp.json() == {"marked_read": 2, "unread_count": 0}
    again = env.post("/notifications/read-all", env.technician, {})
    assert again.json() == {"marked_read": 0, "unread_count": 0}
