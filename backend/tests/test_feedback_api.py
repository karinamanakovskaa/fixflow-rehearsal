"""Customer rating (WEB-02) and the customer's actions in `allowed_actions` (LIFE-09)."""

from typing import Any

from sqlalchemy import func, select

from app.models import AuditEvent, Feedback, ServiceRequest
from tests.parallel import error_code, post_in_parallel
from tests.request_env import Env


def _code(resp: Any) -> str:
    return resp.json()["error"]["code"]


def _actions(env: Env, req: ServiceRequest, hdrs: dict[str, str]) -> set[str]:
    data = env.get(f"/requests/{req.id}", hdrs).json()
    return {a["action"] for a in data["allowed_actions"]}


def _feedback_rows(env: Env, req: ServiceRequest) -> int:
    env.db.expire_all()
    return (
        env.db.scalar(
            select(func.count()).select_from(Feedback).where(Feedback.request_id == req.id)
        )
        or 0
    )


def test_customer_closes_with_a_rating_in_one_step(env: Env) -> None:
    req = env.request("COMPLETED")
    resp = env.move(
        req.id, env.customer, "CLOSED", feedback={"rating": 5, "comment": "  Fast and tidy  "}
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "CLOSED"
    assert data["feedback"]["rating"] == 5
    assert data["feedback"]["comment"] == "Fast and tidy"
    assert "rate" not in {a["action"] for a in data["allowed_actions"]}
    feedback = [e for e in data["timeline"] if e["kind"] == "FEEDBACK"]
    assert len(feedback) == 1 and feedback[0]["details"]["rating"] == 5
    assert feedback[0]["actor_name"] == "customer.a"
    event = env.db.scalar(select(AuditEvent).where(AuditEvent.action == "request.feedback"))
    assert event is not None and event.actor_user_id == env.w.customer_a.id


def test_rating_is_optional_when_closing_and_can_be_given_later(env: Env) -> None:
    req = env.request("COMPLETED")
    assert env.move(req.id, env.customer, "CLOSED").status_code == 200
    assert "rate" in _actions(env, req, env.customer)
    resp = env.post(f"/requests/{req.id}/feedback", env.customer, {"rating": 3})
    assert resp.status_code == 201, resp.text
    assert resp.json()["feedback"] == {
        "rating": 3,
        "comment": "",
        "created_at": resp.json()["feedback"]["created_at"],
    }
    assert "rate" not in _actions(env, req, env.customer)
    again = env.post(f"/requests/{req.id}/feedback", env.customer, {"rating": 4})
    assert (again.status_code, _code(again)) == (409, "FEEDBACK_EXISTS")
    assert _feedback_rows(env, req) == 1


def test_rating_must_be_between_one_and_five(env: Env) -> None:
    req = env.request("CLOSED")
    for bad in (0, 6, "five", None):
        resp = env.post(f"/requests/{req.id}/feedback", env.customer, {"rating": bad})
        assert resp.status_code == 422, bad
    too_long = {"rating": 4, "comment": "x" * 1001}
    assert env.post(f"/requests/{req.id}/feedback", env.customer, too_long).status_code == 422
    assert _feedback_rows(env, req) == 0


def test_only_a_closed_request_can_be_rated(env: Env) -> None:
    for status in ("SUBMITTED", "COMPLETED", "CANCELED"):
        req = env.request(status)
        resp = env.post(f"/requests/{req.id}/feedback", env.customer, {"rating": 4})
        assert (resp.status_code, _code(resp)) == (409, "REQUEST_NOT_CLOSED"), status
        assert "rate" not in _actions(env, req, env.customer)


def test_only_the_requests_customer_rates(env: Env) -> None:
    req = env.request("CLOSED")
    path = f"/requests/{req.id}/feedback"
    assert env.post(path, env.customer2, {"rating": 1}).status_code == 404  # other customer
    assert env.post(path, env.dispatcher, {"rating": 1}).status_code == 403  # staff
    assert env.post(path, env.h(env.w.multi, env.w.org_b), {"rating": 1}).status_code == 404
    assert "rate" not in _actions(env, req, env.dispatcher)
    assert _feedback_rows(env, req) == 0


def test_feedback_in_a_transition_is_only_for_the_customer_closing(env: Env) -> None:
    completed = env.request("COMPLETED")
    staff_close = env.move(
        completed.id, env.dispatcher, "CLOSED", reason="Customer agreed", feedback={"rating": 5}
    )
    assert (staff_close.status_code, _code(staff_close)) == (422, "FEEDBACK_NOT_ALLOWED")
    reopen = env.move(
        completed.id, env.customer, "REOPENED", reason="Still leaks", feedback={"rating": 1}
    )
    assert (reopen.status_code, _code(reopen)) == (422, "FEEDBACK_NOT_ALLOWED")
    env.db.refresh(completed)
    assert completed.status == "COMPLETED"  # nothing changed
    assert _feedback_rows(env, completed) == 0


def test_parallel_ratings_store_exactly_one(env: Env) -> None:
    req = env.request("CLOSED")
    jobs = [(f"/requests/{req.id}/feedback", env.customer, {"rating": n}) for n in range(1, 6)]
    results = post_in_parallel(jobs)
    assert sorted(r["status"] for r in results) == [201, 409, 409, 409, 409]
    assert {error_code(r) for r in results if r["status"] == 409} == {"FEEDBACK_EXISTS"}
    assert _feedback_rows(env, req) == 1


def test_decide_estimate_is_offered_only_while_a_version_waits(env: Env) -> None:
    req = env.request("TRIAGED")
    assert "decide_estimate" not in _actions(env, req, env.customer)
    est = env.post(
        f"/requests/{req.id}/estimates",
        env.dispatcher,
        {"labor_minutes": 60, "labor_rate_tyiyn_per_hour": 100000, "lines": []},
    ).json()
    assert "decide_estimate" not in _actions(env, req, env.customer)  # a draft is invisible
    assert env.post(f"/estimates/{est['id']}/submit", env.dispatcher, {}).status_code == 200
    assert "decide_estimate" in _actions(env, req, env.customer)
    assert "decide_estimate" not in _actions(env, req, env.dispatcher)
    # What is offered is accepted (LIFE-09); afterwards it is no longer offered.
    assert env.post(f"/estimates/{est['id']}/approve", env.customer, {}).status_code == 200
    assert "decide_estimate" not in _actions(env, req, env.customer)
