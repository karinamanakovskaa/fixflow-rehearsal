"""Technician assignments: assign, reschedule, candidates, schedules (SCHED-01..07).

One rule set, `evaluate()`, decides whether a technician can take a visit. The candidate
list and the assignment command both use it, so the list never offers a technician the
server would then refuse.

Concurrency (SCHED-04) is handled by PostgreSQL, never in process memory:
- the request row is locked (`SELECT ... FOR UPDATE`) by the transition service helpers,
  so two commands on the same request run one after another and re-read its status;
- the technician row is locked `FOR NO KEY UPDATE` (always after the request row):
  assignments of one technician run one after another, so the overlap pre-check always
  sees a rival visit committed a moment earlier and answers 409 `ASSIGNMENT_CONFLICT`.
  The mode does not conflict with the `FOR KEY SHARE` lock that foreign-key checks take,
  and disabling the technician or editing their time off (`FOR UPDATE`) waits for it.
  (A shared lock let several inserts race into the GiST EXCLUDE check, where PostgreSQL
  can break the mutual wait only with `deadlock detected` - that surfaced as a 500.)
- the EXCLUDE constraint `ex_assignments_no_overlap` stays the last line of defence for
  writers that do not take the technician lock; its violation is a 409 as well.

Unassign and decline stay plain transitions to TRIAGED (`services/lifecycle.py`).
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.domain import slot_finder
from app.domain.availability import (
    fits_availability,
    local_day_bounds_utc,
    local_window,
    minutes_of,
    week_start,
)
from app.models import (
    Assignment,
    CategoryRequiredSkill,
    OrganizationMembership,
    ServiceCategory,
    ServiceRequest,
    Skill,
    TechnicianAvailability,
    TechnicianProfile,
    TechnicianSkill,
    TechnicianTimeOff,
    User,
)
from app.models.enums import AssignmentStatus, RequestStatus, Role
from app.schemas import scheduling as s
from app.schemas.common import Page, PageParams
from app.schemas.requests import RequestDetail, TransitionIn
from app.services import idempotency, notifications
from app.services.common import audit, utcnow
from app.services.lifecycle import actor_of, apply_transition, check_transition
from app.services.request_access import (
    active_assignment,
    get_visible_request,
    technician_profile_id,
)
from app.services.requests import request_detail, visit_answer

MIN_VISIT = timedelta(minutes=30)
EXCLUDE_CONSTRAINT = "ex_assignments_no_overlap"

# Rejections that mean "the input itself is wrong" -> 422; everything else -> 409.
_INPUT_ERRORS = frozenset({"END_BEFORE_START", "DURATION_TOO_SHORT", "START_IN_PAST"})

# Assignments shown in schedules by default: what occupies time plus finished work.
_SCHEDULE_STATUSES = (
    AssignmentStatus.SCHEDULED.value,
    AssignmentStatus.ACCEPTED.value,
    AssignmentStatus.IN_PROGRESS.value,
    AssignmentStatus.BLOCKED.value,
    AssignmentStatus.COMPLETED.value,
)


@dataclass
class Tech:
    """A technician profile with what the rules need to know about it."""

    profile: TechnicianProfile
    full_name: str
    membership_active: bool
    user_active: bool
    skill_ids: set[uuid.UUID]

    @property
    def id(self) -> uuid.UUID:
        return self.profile.id

    @property
    def can_work(self) -> bool:
        # ROLE-05: a disabled technician (profile, membership or account) gets no new jobs.
        return self.profile.is_active and self.membership_active and self.user_active


def _techs_query(ctx: OrgContext):
    return (
        select(TechnicianProfile, OrganizationMembership, User)
        .join(OrganizationMembership, OrganizationMembership.id == TechnicianProfile.membership_id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(TechnicianProfile.organization_id == ctx.org_id)
    )


def _skill_ids_of(db: Session, tech_ids: list[uuid.UUID]) -> dict[uuid.UUID, set[uuid.UUID]]:
    result: dict[uuid.UUID, set[uuid.UUID]] = {t: set() for t in tech_ids}
    rows = db.execute(
        select(TechnicianSkill.technician_id, TechnicianSkill.skill_id).where(
            TechnicianSkill.technician_id.in_(tech_ids)
        )
    )
    for tech_id, skill_id in rows:
        result[tech_id].add(skill_id)
    return result


def _load_techs(
    db: Session, ctx: OrgContext, tech_id: uuid.UUID | None = None, *, lock: bool = False
) -> list[Tech]:
    stmt = _techs_query(ctx).order_by(User.full_name, TechnicianProfile.id)
    if tech_id is not None:
        stmt = stmt.where(TechnicianProfile.id == tech_id)
    if lock:
        # FOR NO KEY UPDATE on the technician row only (see the module docstring).
        stmt = stmt.with_for_update(of=TechnicianProfile, key_share=True)
    rows = db.execute(stmt).all()
    skills = _skill_ids_of(db, [t.id for t, _, _ in rows])
    return [
        Tech(
            profile=t,
            full_name=u.full_name,
            membership_active=m.is_active,
            user_active=u.is_active,
            skill_ids=skills[t.id],
        )
        for t, m, u in rows
    ]


def _get_tech(db: Session, ctx: OrgContext, tech_id: uuid.UUID, *, lock: bool) -> Tech:
    techs = _load_techs(db, ctx, tech_id, lock=lock)
    if not techs:
        raise ApiError(404, "TECHNICIAN_NOT_FOUND", "Technician not found")
    return techs[0]


def _required_skills(db: Session, category_id: uuid.UUID) -> dict[uuid.UUID, str]:
    rows = db.execute(
        select(Skill.id, Skill.name)
        .join(CategoryRequiredSkill, CategoryRequiredSkill.skill_id == Skill.id)
        .where(CategoryRequiredSkill.category_id == category_id)
        .order_by(Skill.name)
    )
    return {skill_id: name for skill_id, name in rows}


def _skill_names(db: Session, skill_ids: set[uuid.UUID]) -> list[str]:
    if not skill_ids:
        return []
    return list(db.scalars(select(Skill.name).where(Skill.id.in_(skill_ids)).order_by(Skill.name)))


def _availability(db: Session, tech_id: uuid.UUID) -> list[tuple[int, int, int]]:
    rows = db.scalars(
        select(TechnicianAvailability).where(TechnicianAvailability.technician_id == tech_id)
    )
    return [(r.weekday, minutes_of(r.start_time), minutes_of(r.end_time)) for r in rows]


def _rej(code: str, message: str, **details: object) -> s.Rejection:
    return s.Rejection(code=code, message=message, details=details)


# --- the rule set ---------------------------------------------------------------------------


def evaluate(
    db: Session,
    ctx: OrgContext,
    tech: Tech,
    required: dict[uuid.UUID, str],
    start_at: datetime | None,
    end_at: datetime | None,
    *,
    now: datetime,
    ignore_assignment_id: uuid.UUID | None = None,
) -> list[s.Rejection]:
    """Every reason why `tech` cannot take the visit [start_at, end_at). Empty = eligible.

    Without a time window only activity and skills are checked. `ignore_assignment_id` is
    the visit being moved (reschedule suggestions): it does not block its own new time.
    """
    out: list[s.Rejection] = []
    if not tech.can_work:
        out.append(_rej("TECHNICIAN_INACTIVE", "The technician is disabled"))
    missing = [name for skill_id, name in required.items() if skill_id not in tech.skill_ids]
    if missing:
        out.append(
            _rej(
                "MISSING_SKILLS",
                "The technician lacks skills required by the category",
                missing_skills=missing,
            )
        )
    if start_at is None or end_at is None:
        return out

    # SCHED-02: the time itself.
    if end_at <= start_at:
        out.append(_rej("END_BEFORE_START", "end_at must be after start_at"))
    elif end_at - start_at < MIN_VISIT:
        out.append(_rej("DURATION_TOO_SHORT", "A visit lasts at least 30 minutes"))
    if start_at < now:
        out.append(_rej("START_IN_PAST", "A visit cannot start in the past"))
    if any(r.code in _INPUT_ERRORS for r in out):
        return out

    tz = ctx.org.timezone
    window = local_window(start_at, end_at, tz)
    if window is None or not fits_availability(window, _availability(db, tech.id)):
        out.append(
            _rej(
                "OUTSIDE_AVAILABILITY",
                "The visit is not inside one availability interval of the technician",
                timezone=tz,
            )
        )
    time_off = db.scalars(
        select(TechnicianTimeOff)
        .where(
            TechnicianTimeOff.technician_id == tech.id,
            TechnicianTimeOff.start_at < end_at,
            TechnicianTimeOff.end_at > start_at,
        )
        .order_by(TechnicianTimeOff.start_at)
    ).all()
    if time_off:
        out.append(
            _rej(
                "TIME_OFF",
                "The technician is off at this time",
                time_off=[
                    {"start_at": t.start_at.isoformat(), "end_at": t.end_at.isoformat()}
                    for t in time_off
                ],
            )
        )
    # SCHED-03: half-open [start, end): 11-12 and 12-13 do not overlap.
    busy = db.scalars(
        select(Assignment)
        .where(
            Assignment.organization_id == ctx.org_id,
            Assignment.technician_id == tech.id,
            Assignment.is_active.is_(True),
            Assignment.start_at < end_at,
            Assignment.end_at > start_at,
            Assignment.id != ignore_assignment_id if ignore_assignment_id else true(),
        )
        .order_by(Assignment.start_at)
    ).all()
    if busy:
        out.append(
            _rej(
                "OVERLAPS_ASSIGNMENT",
                "The technician already has a visit at this time",
                assignments=[
                    {
                        "id": str(a.id),
                        "start_at": a.start_at.isoformat(),
                        "end_at": a.end_at.isoformat(),
                    }
                    for a in busy
                ],
            )
        )
    return out


def _raise_rejections(rejections: list[s.Rejection]) -> None:
    details = {"rejections": [r.model_dump() for r in rejections]}
    for r in rejections:
        if r.code in _INPUT_ERRORS:
            raise ApiError(422, r.code, r.message, details)
    if [r.code for r in rejections] == ["OVERLAPS_ASSIGNMENT"]:
        raise ApiError(
            409, "ASSIGNMENT_CONFLICT", "The technician already has a visit at this time", details
        )
    raise ApiError(409, "ASSIGNMENT_REJECTED", "The technician cannot take this visit", details)


def _conflict_error() -> ApiError:
    return ApiError(
        409,
        "ASSIGNMENT_CONFLICT",
        "The technician already has a visit at this time",
        {"constraint": EXCLUDE_CONSTRAINT},
    )


def _is_overlap_violation(exc: IntegrityError) -> bool:
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None) == EXCLUDE_CONSTRAINT


def _check_can_schedule(db: Session, ctx: OrgContext, req: ServiceRequest) -> None:
    """Role and source status, with the same check the transition service uses."""
    denial = check_transition(
        actor_of(db, ctx),
        req.status,
        RequestStatus.SCHEDULED,
        None,
        via_assignment=True,
    )
    if denial is not None:
        raise denial


def _schedule(db: Session, ctx: OrgContext, req: ServiceRequest, body: s.AssignIn) -> Assignment:
    """Validate the technician + slot, move TRIAGED -> SCHEDULED and insert the visit.
    The request is locked and in TRIAGED. Flushes, never commits."""
    tech = _get_tech(db, ctx, body.technician_id, lock=True)
    required = _required_skills(db, req.category_id)
    start_at, end_at = body.start_at.astimezone(UTC), body.end_at.astimezone(UTC)
    rejections = evaluate(db, ctx, tech, required, start_at, end_at, now=utcnow())
    if rejections:
        _raise_rejections(rejections)

    apply_transition(
        db,
        ctx,
        req,
        None,
        TransitionIn(to_status=RequestStatus.SCHEDULED),
        via_assignment=True,
    )
    assignment = Assignment(
        organization_id=ctx.org_id,
        request_id=req.id,
        technician_id=tech.id,
        start_at=start_at,
        end_at=end_at,
        timezone=ctx.org.timezone,
        status=AssignmentStatus.SCHEDULED.value,
        assigned_by_user_id=ctx.user_id,
    )
    db.add(assignment)
    try:
        # A concurrent overlapping visit that is not committed yet makes this INSERT
        # wait; once it commits, PostgreSQL raises an exclusion violation here.
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if _is_overlap_violation(exc):
            raise _conflict_error() from exc
        raise
    return assignment


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _is_overlap_violation(exc):
            raise _conflict_error() from exc
        raise


def _snapshot(a: Assignment) -> dict[str, object]:
    return {
        "assignment_id": a.id,
        "technician_id": a.technician_id,
        "start_at": a.start_at.isoformat(),
        "end_at": a.end_at.isoformat(),
        "status": a.status,
    }


# --- commands ----------------------------------------------------------------------------


def _idem_payload(request_id: uuid.UUID, body: s.AssignIn) -> dict[str, object]:
    return {"request_id": request_id, **body.model_dump(mode="json")}


def assign(
    db: Session,
    ctx: OrgContext,
    request_id: uuid.UUID,
    body: s.AssignIn,
    idempotency_key: str | None = None,
) -> RequestDetail:
    """TRIAGED -> SCHEDULED together with a new assignment (LIFE-02, SCHED-02..05).

    With an `Idempotency-Key` a retried command returns the original response instead of
    `409 ILLEGAL_TRANSITION` (API-03).
    """

    def execute() -> RequestDetail:
        req = get_visible_request(db, ctx, request_id, lock=True)
        _check_can_schedule(db, ctx, req)
        assignment = _schedule(db, ctx, req, body)
        audit(
            db, ctx, "assignment.created", "assignment", assignment.id, None, _snapshot(assignment)
        )
        notifications.assignment_event(db, ctx, "assignment.created", req, assignment)
        db.flush()
        return request_detail(db, ctx, req)

    return idempotency.run(
        db,
        ctx,
        scope="assignment.create",
        key=idempotency_key,
        payload=_idem_payload(request_id, body),
        execute=execute,
        out_model=RequestDetail,
        status_code=201,
        commit=_commit,
    )


def reschedule(
    db: Session,
    ctx: OrgContext,
    request_id: uuid.UUID,
    body: s.RescheduleIn,
    idempotency_key: str | None = None,
) -> RequestDetail:
    """Change time and/or technician of a visit that has not started (LIFE-03, SCHED-05).

    One transaction: the old assignment becomes UNASSIGNED (its row stays), the request
    goes SCHEDULED/ACCEPTED -> TRIAGED -> SCHEDULED through the transition service, and a
    new assignment is inserted. If the new slot is refused, nothing changes. The reason
    is mandatory (schema) and is stored on the old assignment, in history and in audit.
    """

    def execute() -> RequestDetail:
        req = get_visible_request(db, ctx, request_id, lock=True)
        old = active_assignment(db, req, lock=True)
        if old is None or req.status not in (RequestStatus.SCHEDULED, RequestStatus.ACCEPTED):
            raise ApiError(
                409,
                "NOTHING_TO_RESCHEDULE",
                "Only a visit that has not started yet can be rescheduled",
                {"status": req.status},
            )
        before = _snapshot(old)
        apply_transition(
            db, ctx, req, old, TransitionIn(to_status=RequestStatus.TRIAGED, reason=body.reason)
        )
        db.flush()  # the old visit no longer occupies the slot for the overlap check
        assignment = _schedule(db, ctx, req, body)
        audit(
            db,
            ctx,
            "assignment.rescheduled",
            "assignment",
            assignment.id,
            before,
            {**_snapshot(assignment), "reason": body.reason},
        )
        notifications.assignment_event(
            db, ctx, "assignment.rescheduled", req, assignment, previous=old
        )
        db.flush()
        return request_detail(db, ctx, req)

    return idempotency.run(
        db,
        ctx,
        scope="assignment.reschedule",
        key=idempotency_key,
        payload=_idem_payload(request_id, body),
        execute=execute,
        out_model=RequestDetail,
        commit=_commit,
    )


# --- candidates ----------------------------------------------------------------------------


def _load(
    db: Session, ctx: OrgContext, tech_ids: list[uuid.UUID], day: date
) -> dict[uuid.UUID, s.Load]:
    """Active visits and minutes per technician on the local `day` and its week."""
    tz = ctx.org.timezone
    day_start, day_end = local_day_bounds_utc(day, 1, tz)
    week_from, week_to = local_day_bounds_utc(week_start(day), 7, tz)
    rows = db.execute(
        select(Assignment.technician_id, Assignment.start_at, Assignment.end_at).where(
            Assignment.organization_id == ctx.org_id,
            Assignment.technician_id.in_(tech_ids),
            Assignment.is_active.is_(True),
            Assignment.start_at < week_to,
            Assignment.end_at > week_from,
        )
    ).all()
    acc = {t: [0, 0, 0, 0] for t in tech_ids}
    for tech_id, start, end in rows:
        minutes = int((end - start).total_seconds() // 60)
        acc[tech_id][2] += 1
        acc[tech_id][3] += minutes
        if start < day_end and end > day_start:
            acc[tech_id][0] += 1
            acc[tech_id][1] += minutes
    return {
        t: s.Load(day=day, visits_day=v[0], minutes_day=v[1], visits_week=v[2], minutes_week=v[3])
        for t, v in acc.items()
    }


def candidates(
    db: Session,
    ctx: OrgContext,
    request_id: uuid.UUID,
    page: PageParams,
    *,
    start_at: datetime | None,
    end_at: datetime | None,
    eligible_only: bool,
) -> Page[s.CandidateOut]:
    """Every technician of the org with skills, availability, load and the reasons why
    they cannot take the visit (SCHED-05). Eligible first, then the least loaded."""
    if (start_at is None) != (end_at is None):
        raise ApiError(422, "WINDOW_INCOMPLETE", "Give both start_at and end_at, or neither")
    req = get_visible_request(db, ctx, request_id)
    if start_at is not None and end_at is not None:
        start_at, end_at = start_at.astimezone(UTC), end_at.astimezone(UTC)
    required = _required_skills(db, req.category_id)
    techs = _load_techs(db, ctx)
    now = utcnow()
    load_day = (start_at or now).astimezone(local_tz(ctx)).date()
    loads = _load(db, ctx, [t.id for t in techs], load_day)

    items: list[s.CandidateOut] = []
    for tech in techs:
        rejections = evaluate(db, ctx, tech, required, start_at, end_at, now=now)
        missing = next(
            (r.details["missing_skills"] for r in rejections if r.code == "MISSING_SKILLS"), []
        )
        items.append(
            s.CandidateOut(
                technician_id=tech.id,
                full_name=tech.full_name,
                is_active=tech.can_work,
                skill_names=_skill_names(db, tech.skill_ids),
                missing_skills=list(missing),
                time_checked=start_at is not None,
                eligible=not rejections,
                rejections=rejections,
                load=loads[tech.id],
            )
        )
    if eligible_only:
        items = [c for c in items if c.eligible]
    items.sort(key=lambda c: (not c.eligible, c.load.minutes_week, c.full_name))
    return Page(
        items=items[page.offset : page.offset + page.limit],
        total=len(items),
        limit=page.limit,
        offset=page.offset,
    )


# --- Smart Slot Finder (WEB-09) ---------------------------------------------------------------

SLOT_SEARCH_DAYS = 7
SLOT_RANKING = [
    "whole visit inside the customer's preferred window",
    "ends before the SLA deadline",
    "less loaded technician that day",
    "earlier start",
]


def _visit_to_move(db: Session, ctx: OrgContext, req: ServiceRequest) -> Assignment | None:
    """The planned visit a dispatcher may reschedule now (same rule as `reschedule` and the
    `reschedule` allowed action), or None when the request is not in that state."""
    if req.status not in (RequestStatus.SCHEDULED, RequestStatus.ACCEPTED):
        return None
    current = active_assignment(db, req)
    if current is None:
        return None
    if check_transition(actor_of(db, ctx), req.status, RequestStatus.TRIAGED, current) is not None:
        return None
    return current


def suggest_slots(
    db: Session, ctx: OrgContext, request_id: uuid.UUID, *, reschedule: bool = False
) -> s.SlotSuggestionsOut:
    """The 3 best visit times for a request that can be assigned or rescheduled now.

    The search itself is the pure `domain/slot_finder.py`; every suggestion it picks is
    re-checked with `evaluate()`, the rule set of the assignment endpoint, so a suggestion
    is always something `POST /requests/{id}/assignment` (or `/assignment/reschedule` for a
    planned visit) accepts at this moment.

    Phase 14, `reschedule=True`: the planned visit of a SCHEDULED/ACCEPTED request is the
    one being moved: its own time does not block the search and the same technician + time
    is not offered. The customer's new window (CANNOT_ATTEND updates `preferred_*`) ranks
    first.
    """
    req = get_visible_request(db, ctx, request_id)
    moving: Assignment | None = None
    if reschedule:
        moving = _visit_to_move(db, ctx, req)
        if moving is None:
            raise ApiError(
                409,
                "NOTHING_TO_RESCHEDULE",
                "Only a visit that has not started yet can be rescheduled",
                {"status": req.status},
            )
    else:
        _check_can_schedule(db, ctx, req)
    category = db.get(ServiceCategory, req.category_id)
    duration = category.default_duration_minutes if category is not None else 60
    required = _required_skills(db, req.category_id)
    now = utcnow()
    tz = ctx.org.timezone
    first_day = now.astimezone(local_tz(ctx)).date()
    range_start, range_end = local_day_bounds_utc(first_day, SLOT_SEARCH_DAYS, tz)

    techs = [
        t
        for t in _load_techs(db, ctx)
        if t.can_work and all(skill_id in t.skill_ids for skill_id in required)
    ]
    ids = [t.id for t in techs]
    visits: dict[uuid.UUID, list[tuple[datetime, datetime]]] = {t: [] for t in ids}
    time_off: dict[uuid.UUID, list[tuple[datetime, datetime]]] = {t: [] for t in ids}
    weekly: dict[uuid.UUID, list[tuple[int, int, int]]] = {t: [] for t in ids}
    if ids:
        for tech_id, start, end in db.execute(
            select(Assignment.technician_id, Assignment.start_at, Assignment.end_at).where(
                Assignment.organization_id == ctx.org_id,
                Assignment.technician_id.in_(ids),
                Assignment.is_active.is_(True),
                Assignment.start_at < range_end,
                Assignment.end_at > range_start,
                Assignment.id != moving.id if moving is not None else true(),
            )
        ):
            visits[tech_id].append((start, end))
        for tech_id, start, end in db.execute(
            select(
                TechnicianTimeOff.technician_id,
                TechnicianTimeOff.start_at,
                TechnicianTimeOff.end_at,
            ).where(
                TechnicianTimeOff.technician_id.in_(ids),
                TechnicianTimeOff.start_at < range_end,
                TechnicianTimeOff.end_at > range_start,
            )
        ):
            time_off[tech_id].append((start, end))
        for r in db.scalars(
            select(TechnicianAvailability).where(TechnicianAvailability.technician_id.in_(ids))
        ):
            weekly[r.technician_id].append(
                (r.weekday, minutes_of(r.start_time), minutes_of(r.end_time))
            )

    by_id = {t.id: t for t in techs}

    def accept(slot: slot_finder.Suggestion) -> bool:
        tech = by_id[slot.technician_id]
        if (
            moving is not None
            and slot.technician_id == moving.technician_id
            and slot.start_at == moving.start_at
        ):
            return False  # "move it to where it already is" is not a suggestion
        return not evaluate(
            db,
            ctx,
            tech,
            required,
            slot.start_at,
            slot.end_at,
            now=now,
            ignore_assignment_id=moving.id if moving is not None else None,
        )

    picked = slot_finder.suggest(
        [
            slot_finder.TechInput(
                id=t.id,
                name=t.full_name,
                weekly=weekly[t.id],
                time_off=time_off[t.id],
                visits=visits[t.id],
            )
            for t in techs
        ],
        slot_finder.SlotQuery(
            now=now,
            timezone=tz,
            duration_minutes=duration,
            preferred_start=req.preferred_start_at,
            preferred_end=req.preferred_end_at,
            # A paused SLA has no running deadline: nothing to rank by.
            sla_due_at=req.sla_due_at if req.sla_paused_at is None else None,
            days=SLOT_SEARCH_DAYS,
        ),
        accept=accept,
    )
    return s.SlotSuggestionsOut(
        items=[s.SlotSuggestion.model_validate(p, from_attributes=True) for p in picked],
        duration_minutes=duration,
        timezone=tz,
        searched_from=max(now, range_start),
        searched_to=range_end,
        ranking=SLOT_RANKING,
    )


def local_tz(ctx: OrgContext) -> ZoneInfo:
    return ZoneInfo(ctx.org.timezone)


# --- schedules (SCHED-07) --------------------------------------------------------------------


def schedule(
    db: Session,
    ctx: OrgContext,
    day: date,
    view: str,
    technician_id: uuid.UUID | None,
    *,
    include_ended: bool = False,
) -> s.ScheduleOut:
    """Day or week (Monday-Sunday) timeline per technician, in the org timezone.

    Staff see every technician (or one, with `technician_id`); a technician sees only
    themselves.
    """
    tz = ctx.org.timezone
    first = day if view == "day" else week_start(day)
    n_days = 1 if view == "day" else 7
    range_start, range_end = local_day_bounds_utc(first, n_days, tz)
    days = [first + timedelta(days=i) for i in range(n_days)]

    if ctx.role is Role.TECHNICIAN:
        own = technician_profile_id(db, ctx)
        if own is None or (technician_id is not None and technician_id != own):
            raise ApiError(404, "TECHNICIAN_NOT_FOUND", "Technician not found")
        technician_id = own
    techs = _load_techs(db, ctx, technician_id)
    if technician_id is not None and not techs:
        raise ApiError(404, "TECHNICIAN_NOT_FOUND", "Technician not found")
    zone = local_tz(ctx)
    return s.ScheduleOut(
        view="day" if view == "day" else "week",
        timezone=tz,
        days=days,
        start_at=range_start,
        end_at=range_end,
        technicians=[
            _tech_schedule(db, ctx, tech, days, zone, range_start, range_end, include_ended)
            for tech in techs
        ],
    )


def _tech_schedule(
    db: Session,
    ctx: OrgContext,
    tech: Tech,
    days: list[date],
    zone: ZoneInfo,
    range_start: datetime,
    range_end: datetime,
    include_ended: bool,
) -> s.TechnicianSchedule:
    weekly = _availability(db, tech.id)
    windows = [
        s.ScheduleWindow(
            day=d,
            start_at=_at(d, start, zone),
            end_at=_at(d, end, zone),
        )
        for d in days
        for weekday, start, end in sorted(weekly)
        if weekday == d.weekday()
    ]
    time_off = db.scalars(
        select(TechnicianTimeOff)
        .where(
            TechnicianTimeOff.technician_id == tech.id,
            TechnicianTimeOff.start_at < range_end,
            TechnicianTimeOff.end_at > range_start,
        )
        .order_by(TechnicianTimeOff.start_at)
    ).all()
    stmt = (
        select(Assignment, ServiceRequest.title, ServiceRequest.status)
        .join(ServiceRequest, ServiceRequest.id == Assignment.request_id)
        .where(
            Assignment.organization_id == ctx.org_id,
            Assignment.technician_id == tech.id,
            Assignment.start_at < range_end,
            Assignment.end_at > range_start,
        )
        .order_by(Assignment.start_at, Assignment.created_at)
    )
    if not include_ended:
        stmt = stmt.where(Assignment.status.in_(_SCHEDULE_STATUSES))
    rows = db.execute(stmt).all()
    active = [a for a, _, _ in rows if a.is_active]

    items: list[s.ScheduleAssignment] = []
    for a, title, req_status in rows:
        conflicts: list[str] = []
        if a.is_active:
            window = local_window(a.start_at, a.end_at, ctx.org.timezone)
            if window is None or not fits_availability(window, weekly):
                conflicts.append("OUTSIDE_AVAILABILITY")
            if any(t.start_at < a.end_at and t.end_at > a.start_at for t in time_off):
                conflicts.append("TIME_OFF")
            if not tech.can_work:
                conflicts.append("TECHNICIAN_INACTIVE")
            if any(
                o.id != a.id and o.start_at < a.end_at and o.end_at > a.start_at for o in active
            ):
                conflicts.append("OVERLAP")
        items.append(
            s.ScheduleAssignment(
                id=a.id,
                request_id=a.request_id,
                request_title=title,
                request_status=RequestStatus(req_status),
                status=a.status,
                is_active=a.is_active,
                start_at=a.start_at,
                end_at=a.end_at,
                timezone=a.timezone,
                conflicts=conflicts,
                customer_response=visit_answer(a),
            )
        )
    return s.TechnicianSchedule(
        technician_id=tech.id,
        full_name=tech.full_name,
        is_active=tech.can_work,
        availability=windows,
        time_off=[time_off_out(t) for t in time_off],
        assignments=items,
        has_conflicts=any(i.conflicts for i in items),
    )


def _at(day: date, minutes: int, zone: ZoneInfo) -> datetime:
    """Local `day` + `minutes` after local midnight, as a UTC instant (1440 = next day)."""
    local = datetime.combine(day, time(0, 0), tzinfo=zone) + timedelta(minutes=minutes)
    return local.astimezone(UTC)


def time_off_out(t: TechnicianTimeOff) -> s.TimeOffOut:
    return s.TimeOffOut(
        id=t.id,
        technician_id=t.technician_id,
        start_at=t.start_at,
        end_at=t.end_at,
        reason=t.reason,
    )
