"""SLA escalation scan (SLA-06, SLA-07, E2E-07): one escalation per request, even when
the scan is repeated or runs twice at the same moment."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app import cli
from app.models import AuditEvent, Notification, ServiceRequest, SlaEscalation
from app.models.enums import SlaEventKind
from app.services import notifications, sla
from tests.request_env import Env
from tests.sla_helpers import FAR_MONDAY, PAST_MONDAY, event, local, office_hours

K = SlaEventKind
NOW = datetime.now(UTC)


@pytest.fixture
def overdue(env: Env) -> ServiceRequest:
    """HIGH request whose deadline (PAST_MONDAY 17:00) passed at least a week ago."""
    office_hours(env.db, env.w.org_a)
    req = env.request(title="Overdue boiler", priority="HIGH")
    event(env.db, req, K.STARTED, local(PAST_MONDAY, "09:00"))
    return req


def _escalations(db: Session, req: ServiceRequest) -> int:
    db.expire_all()
    return (
        db.scalar(
            select(func.count())
            .select_from(SlaEscalation)
            .where(SlaEscalation.request_id == req.id)
        )
        or 0
    )


def _notifications(db: Session, req: ServiceRequest) -> list[Notification]:
    db.expire_all()
    return list(
        db.scalars(
            select(Notification).where(
                Notification.request_id == req.id, Notification.type == "sla.overdue"
            )
        )
    )


def test_repeated_scan_escalates_once(env: Env, overdue: ServiceRequest) -> None:
    first = sla.scan(env.db, NOW)
    assert (first.overdue, first.escalated) == (1, 1)
    second = sla.scan(env.db, NOW + timedelta(hours=1))
    assert (second.overdue, second.escalated) == (1, 0)

    assert _escalations(env.db, overdue) == 1
    staff = set(notifications.staff_user_ids(env.db, env.w.org_a.id))
    sent = _notifications(env.db, overdue)
    assert {n.recipient_user_id for n in sent} == staff  # one per dispatcher/admin
    assert len(sent) == len(staff)
    assert all(n.organization_id == env.w.org_a.id for n in sent)
    assert datetime.fromisoformat(sent[0].payload["due_at"]) == local(PAST_MONDAY, "17:00")

    audits = env.db.scalars(
        select(AuditEvent).where(
            AuditEvent.action == "sla.escalated", AuditEvent.object_id == str(overdue.id)
        )
    ).all()
    assert len(audits) == 1
    assert audits[0].actor_user_id is None


def test_escalation_is_unique_in_the_database(env: Env, overdue: ServiceRequest) -> None:
    sla.scan(env.db, NOW)
    env.db.add(
        SlaEscalation(
            organization_id=overdue.organization_id,
            request_id=overdue.id,
            due_at=NOW,
            priority="HIGH",
        )
    )
    with pytest.raises(IntegrityError):
        env.db.commit()
    env.db.rollback()


def test_concurrent_scans_escalate_once(
    env: Env, overdue: ServiceRequest, session_factory: sessionmaker[Session]
) -> None:
    barrier = threading.Barrier(2)

    def run(_: int) -> int:
        with session_factory() as db:
            barrier.wait()
            return sla.scan(db, NOW).escalated

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, range(2)))

    assert sorted(results) == [0, 1]
    assert _escalations(env.db, overdue) == 1
    staff = notifications.staff_user_ids(env.db, env.w.org_a.id)
    assert len(_notifications(env.db, overdue)) == len(staff)


def test_not_due_paused_and_completed_requests_are_not_escalated(
    env: Env, overdue: ServiceRequest
) -> None:
    future = env.request(title="Due next year", priority="LOW")
    event(env.db, future, K.STARTED, local(FAR_MONDAY, "09:00"))
    paused = env.request(title="Waiting for approval", priority="HIGH")
    event(env.db, paused, K.STARTED, local(PAST_MONDAY, "09:00"))
    event(env.db, paused, K.PAUSED, local(PAST_MONDAY, "10:00"))  # 1 h used, then paused
    done = env.request("COMPLETED", title="Completed late", priority="HIGH")
    event(env.db, done, K.STARTED, local(PAST_MONDAY, "09:00"))
    event(env.db, done, K.STOPPED, local(PAST_MONDAY + timedelta(days=3), "09:00"))

    result = sla.scan(env.db, NOW)
    assert result.escalated == 1
    for req in (future, paused, done):
        assert _escalations(env.db, req) == 0
        assert _notifications(env.db, req) == []
    assert _escalations(env.db, overdue) == 1


def test_overdue_before_the_pause_is_escalated(env: Env) -> None:
    office_hours(env.db, env.w.org_a)
    req = env.request(priority="HIGH")
    event(env.db, req, K.STARTED, local(PAST_MONDAY, "09:00"))
    event(env.db, req, K.PAUSED, local(PAST_MONDAY + timedelta(days=1), "12:00"))
    assert sla.scan(env.db, NOW).escalated == 1


def test_escalation_shows_in_the_queue_and_in_details(env: Env, overdue: ServiceRequest) -> None:
    sla.scan(env.db, NOW)
    item = env.get("/sla/overdue", env.dispatcher).json()["items"][0]
    assert item["id"] == str(overdue.id)
    assert item["escalated_at"] is not None
    details = env.get(f"/requests/{overdue.id}", env.dispatcher).json()["sla"]
    assert details["status"] == "OVERDUE"
    assert details["escalated_at"] == item["escalated_at"]
    # The customer is not told about the internal escalation.
    assert env.get(f"/requests/{overdue.id}", env.customer).json()["sla"]["escalated_at"] is None
    # The dispatcher got the notification in the feed of org A.
    feed = env.get("/notifications", env.dispatcher).json()["items"]
    assert [n["type"] for n in feed].count("sla.overdue") == 1


def test_scan_before_the_deadline_escalates_nothing(env: Env) -> None:
    office_hours(env.db, env.w.org_a)
    req = env.request(priority="HIGH")
    event(env.db, req, K.STARTED, local(FAR_MONDAY, "09:00"))
    before = local(FAR_MONDAY, "17:00").astimezone(UTC)
    assert sla.scan(env.db, before).escalated == 0
    assert sla.scan(env.db, before + timedelta(seconds=1)).escalated == 1


def test_cli_command(
    env: Env,
    overdue: ServiceRequest,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """SLA-07: a reproducible local command; repeating it changes nothing."""
    monkeypatch.setattr(cli, "get_sessionmaker", lambda: session_factory)
    assert cli.main(["sla-scan", "--now", NOW.isoformat()]) == 0
    assert "escalated=1" in capsys.readouterr().out
    assert cli.main(["sla-scan"]) == 0
    assert "escalated=0" in capsys.readouterr().out
    assert _escalations(env.db, overdue) == 1
    with pytest.raises(SystemExit):
        cli.main(["sla-scan", "--now", "2026-11-20T12:00:00"])  # no timezone -> refused
