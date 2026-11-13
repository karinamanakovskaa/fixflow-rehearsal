"""Preventive maintenance generation (PM-02/03/04/05, E2E): every due occurrence gets
exactly one request, also when runs repeat or overlap; retired assets and disabled plans
generate nothing; generated requests follow the normal request lifecycle."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app import cli
from app.models import (
    Asset,
    AssetServiceHistory,
    AuditEvent,
    MaintenancePlan,
    RequestStatusHistory,
    ServiceRequest,
    SlaEvent,
)
from app.models.enums import AssetStatus, SlaEventKind
from app.schemas.maintenance import GenerateResult
from app.services import maintenance
from tests.factories import make_asset, make_property, membership_of
from tests.request_env import Env
from tests.sla_helpers import office_hours

WEEKLY_FIRST = date(2026, 10, 5)  # a Monday
AS_OF = date(2026, 11, 2)
WEEKLY_DATES = [
    date(2026, 10, 5),
    date(2026, 10, 12),
    date(2026, 10, 19),
    date(2026, 10, 26),
    date(2026, 11, 2),
]


def make_plan(
    env: Env,
    *,
    asset: Asset | None = None,
    first_date: date = WEEKLY_FIRST,
    frequency: str = "WEEKLY",
    title: str = "Quarterly filter check",
) -> MaintenancePlan:
    plan = MaintenancePlan(
        organization_id=env.w.org_a.id,
        asset_id=(asset or env.asset_a).id,
        category_id=env.category_a.id,
        title=title,
        description="Check and clean the filters of the unit.",
        priority="LOW",
        first_date=first_date,
        frequency=frequency,
        created_by_user_id=env.w.dispatcher_a.id,
    )
    env.db.add(plan)
    env.db.commit()
    return plan


def generated(db: Session, plan: MaintenancePlan) -> list[ServiceRequest]:
    db.expire_all()
    return list(
        db.scalars(
            select(ServiceRequest)
            .where(ServiceRequest.maintenance_plan_id == plan.id)
            .order_by(ServiceRequest.occurrence_date)
        )
    )


def run(env: Env, as_of: date = AS_OF) -> GenerateResult:
    """One generation run for org A, committed (as the CLI does per org)."""
    result = maintenance.generate_org(env.db, env.w.org_a.id, as_of)
    env.db.commit()
    return result


def test_generates_every_due_weekly_occurrence_up_to_as_of(env: Env) -> None:
    plan = make_plan(env)
    result = run(env)
    assert (result.plans_checked, result.created, result.already_existing) == (1, 5, 0)
    rows = generated(env.db, plan)
    assert [r.occurrence_date for r in rows] == WEEKLY_DATES
    assert sorted(result.created_request_ids) == sorted(r.id for r in rows)
    for r in rows:
        assert r.status == "SUBMITTED"
        assert r.title == plan.title and r.priority == "LOW"
        assert r.asset_id == env.asset_a.id and r.property_id == env.property_a.id
        assert r.created_by_user_id is None  # created by the CLI/system


def test_monthly_plan_uses_the_last_day_of_short_months(env: Env) -> None:
    plan = make_plan(env, first_date=date(2026, 1, 31), frequency="MONTHLY")
    run(env, date(2026, 4, 30))
    assert [r.occurrence_date for r in generated(env.db, plan)] == [
        date(2026, 1, 31),
        date(2026, 2, 28),
        date(2026, 3, 31),
        date(2026, 4, 30),
    ]


def test_generated_request_has_history_audit_sla_and_asset_history(env: Env) -> None:
    office_hours(env.db, env.w.org_a)  # an SLA deadline needs working hours
    plan = make_plan(env, first_date=AS_OF)
    run(env)
    (req,) = generated(env.db, plan)
    history = env.db.scalars(
        select(RequestStatusHistory).where(RequestStatusHistory.request_id == req.id)
    ).all()
    assert [(h.from_status, h.to_status) for h in history] == [(None, "SUBMITTED")]
    audit = env.db.scalars(
        select(AuditEvent).where(
            AuditEvent.action == "request.created", AuditEvent.object_id == str(req.id)
        )
    ).one()
    assert audit.organization_id == env.w.org_a.id
    assert audit.after is not None
    assert audit.after["maintenance_plan_id"] == str(plan.id)
    assert audit.after["occurrence_date"] == AS_OF.isoformat()
    sla = env.db.scalars(select(SlaEvent).where(SlaEvent.request_id == req.id)).all()
    assert [(e.kind, e.priority) for e in sla] == [(SlaEventKind.STARTED.value, "LOW")]
    assert req.sla_due_at is not None
    asset_events = env.db.scalars(
        select(AssetServiceHistory.event_type).where(AssetServiceHistory.request_id == req.id)
    ).all()
    assert asset_events == ["REQUEST_SUBMITTED"]


def test_request_belongs_to_the_owner_of_the_property(env: Env) -> None:
    plan = make_plan(env)  # asset_a is on property_a, owned by customer_a
    run(env)
    owner = membership_of(env.db, env.w.org_a, env.w.customer_a).id
    assert {r.customer_membership_id for r in generated(env.db, plan)} == {owner}


def test_request_without_owner_when_property_has_none(env: Env) -> None:
    site = make_property(env.db, env.w.org_a, None, name="Boiler room", address="3 Tokombaev")
    plan = make_plan(env, asset=make_asset(env.db, site, "BOILER-9"))
    run(env)
    assert {r.customer_membership_id for r in generated(env.db, plan)} == {None}


def test_repeated_run_creates_nothing_new(env: Env) -> None:
    plan = make_plan(env)
    assert run(env).created == 5
    again = run(env)
    assert (again.created, again.already_existing) == (0, 5)
    later = run(env, date(2026, 11, 9))  # one more week is due now
    assert (later.created, later.already_existing) == (1, 5)
    assert len(generated(env.db, plan)) == 6


def test_concurrent_runs_never_duplicate_an_occurrence(
    env: Env, session_factory: sessionmaker[Session]
) -> None:
    plan = make_plan(env)
    second = make_plan(env, frequency="MONTHLY", title="Monthly pressure check")
    barrier = threading.Barrier(3)

    def worker(_: int) -> int:
        with session_factory() as db:
            barrier.wait()
            result = maintenance.generate_org(db, env.w.org_a.id, AS_OF)
            db.commit()
            return result.created

    with ThreadPoolExecutor(max_workers=3) as pool:
        created = list(pool.map(worker, range(3)))

    # Weekly: 5 occurrences; monthly from 2026-10-05: 10-05 only (11-05 is after as_of).
    assert sum(created) == 6
    assert len(generated(env.db, plan)) == 5
    assert len(generated(env.db, second)) == 1
    total = env.db.scalar(
        select(func.count()).select_from(AuditEvent).where(AuditEvent.action == "request.created")
    )
    assert total == 6  # side effects only for rows that were really inserted


def test_concurrent_cli_runs_never_duplicate(
    env: Env, session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = make_plan(env)
    monkeypatch.setattr(cli, "get_sessionmaker", lambda: session_factory)
    barrier = threading.Barrier(2)

    def worker(_: int) -> int:
        barrier.wait()
        return cli.main(["pm-generate", "--as-of", AS_OF.isoformat()])

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(worker, range(2))) == [0, 0]
    assert [r.occurrence_date for r in generated(env.db, plan)] == WEEKLY_DATES


def test_database_rejects_a_second_request_for_one_occurrence(env: Env) -> None:
    plan = make_plan(env, first_date=AS_OF)
    run(env)
    (req,) = generated(env.db, plan)
    env.db.add(
        ServiceRequest(
            organization_id=req.organization_id,
            title=req.title,
            description=req.description,
            category_id=req.category_id,
            property_id=req.property_id,
            priority=req.priority,
            maintenance_plan_id=plan.id,
            occurrence_date=AS_OF,
        )
    )
    with pytest.raises(IntegrityError):
        env.db.commit()
    env.db.rollback()


def test_retired_asset_generates_nothing_and_keeps_past_requests(env: Env) -> None:
    plan = make_plan(env)
    run(env, date(2026, 10, 12))
    assert len(generated(env.db, plan)) == 2
    env.asset_a.status = AssetStatus.RETIRED.value
    env.db.commit()

    result = run(env)
    assert result.created == 0
    assert [(sk.plan_id, sk.reason) for sk in result.skipped] == [(plan.id, "ASSET_RETIRED")]
    assert len(generated(env.db, plan)) == 2  # history stays


def test_disabled_plan_generates_nothing_and_keeps_past_requests(env: Env) -> None:
    plan = make_plan(env)
    run(env, date(2026, 10, 12))
    plan.is_active = False
    env.db.commit()
    result = run(env)
    assert (result.plans_checked, result.created) == (0, 0)
    assert len(generated(env.db, plan)) == 2


def test_inactive_category_is_skipped(env: Env) -> None:
    plan = make_plan(env)
    env.category_a.is_active = False
    env.db.commit()
    result = run(env)
    assert result.created == 0
    assert [sk.reason for sk in result.skipped] == ["CATEGORY_INACTIVE"]
    assert generated(env.db, plan) == []


def test_plan_starting_after_as_of_generates_nothing(env: Env) -> None:
    plan = make_plan(env, first_date=date(2026, 11, 3))
    result = run(env)
    assert (result.plans_checked, result.created) == (0, 0)
    assert generated(env.db, plan) == []


def test_other_organization_plans_are_not_touched(env: Env) -> None:
    plan_b = MaintenancePlan(
        organization_id=env.w.org_b.id,
        asset_id=env.asset_b.id,
        category_id=env.category_b.id,
        title="Panel inspection",
        description="Inspect the electrical panel and breakers.",
        priority="NORMAL",
        first_date=WEEKLY_FIRST,
        frequency="WEEKLY",
        created_by_user_id=env.w.admin_b.id,
    )
    env.db.add(plan_b)
    env.db.commit()
    result = maintenance.generate_org(env.db, env.w.org_a.id, AS_OF)
    env.db.commit()
    assert result.plans_checked == 0
    assert generated(env.db, plan_b) == []


def test_cli_generates_for_every_organization(
    env: Env,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    plan = make_plan(env)
    monkeypatch.setattr(cli, "get_sessionmaker", lambda: session_factory)
    assert cli.main(["pm-generate", "--as-of", "2026-11-02"]) == 0
    assert "created=5" in capsys.readouterr().out
    assert cli.main(["pm-generate", "--as-of", "2026-11-02"]) == 0
    assert "created=0, already_existing=5" in capsys.readouterr().out
    assert len(generated(env.db, plan)) == 5
    with pytest.raises(SystemExit):
        cli.main(["pm-generate", "--as-of", "20.11.2026"])  # not ISO -> refused
