"""Concurrent estimate decisions (EST-03, SEC-07).

Approve and reject of one waiting estimate arrive at the same moment from two
connections. The decision is a conditional `UPDATE ... WHERE status = 'AWAITING_APPROVAL'`:
PostgreSQL lets the first one change the row, the second one re-checks the condition after
the first commit, finds nothing and gets 409.
"""

from sqlalchemy import select

from app.models import AuditEvent, Estimate
from tests.parallel import error_code, post_in_parallel
from tests.request_env import Env


def _waiting_estimate(env: Env, title: str) -> str:
    req = env.request("TRIAGED", title=title)
    body = {"labor_minutes": 60, "labor_rate_tyiyn_per_hour": 100000, "lines": []}
    est = env.post(f"/requests/{req.id}/estimates", env.dispatcher, body).json()
    assert env.post(f"/estimates/{est['id']}/submit", env.dispatcher, {}).status_code == 200
    return est["id"]


def test_approve_and_reject_at_the_same_time_exactly_one_wins(env: Env) -> None:
    for attempt in range(5):  # repeat: each round is a fresh race
        est_id = _waiting_estimate(env, f"Boiler repair round {attempt}")
        results = post_in_parallel(
            [
                (f"/estimates/{est_id}/approve", env.customer, {}),
                (f"/estimates/{est_id}/reject", env.customer, {"reason": "Too expensive"}),
            ]
        )
        statuses = sorted(r["status"] for r in results)
        assert statuses == [200, 409], results
        loser = next(r for r in results if r["status"] == 409)
        assert error_code(loser) == "ESTIMATE_NOT_AWAITING_APPROVAL"
        winner = next(r for r in results if r["status"] == 200)

        env.db.expire_all()
        stored = env.db.get(Estimate, winner["body"]["id"])
        assert stored is not None and stored.status == winner["body"]["status"]
        decisions = env.db.scalars(
            select(AuditEvent.action).where(
                AuditEvent.object_id == est_id,
                AuditEvent.action.in_(("estimate.approved", "estimate.rejected")),
            )
        ).all()
        assert len(decisions) == 1


def test_two_identical_approvals_at_the_same_time_one_wins(env: Env) -> None:
    """A double click without an idempotency key: one 200, one 409, one audit event."""
    est_id = _waiting_estimate(env, "Double click on approve")
    results = post_in_parallel(
        [
            (f"/estimates/{est_id}/approve", env.customer, {}),
            (f"/estimates/{est_id}/approve", env.customer, {}),
        ]
    )
    assert sorted(r["status"] for r in results) == [200, 409], results
    events = env.db.scalars(
        select(AuditEvent).where(
            AuditEvent.object_id == est_id, AuditEvent.action == "estimate.approved"
        )
    ).all()
    assert len(events) == 1
