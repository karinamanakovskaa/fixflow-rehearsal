"""Demo service requests (SEED-02): scenarios from `app/seeding/scenarios.py` turned into a
consistent history.

A scenario names the final path of a request (`SUBMITTED -> TRIAGED -> ...`). The builder
replays it step by step with timestamps relative to the moment the seed runs, and writes
the same rows the real services write: status history, assignment, estimates, material
write-offs, notes, photos, feedback, SLA events, asset history and audit events.

Why rows and not the services: every service stamps "now" and refuses visits in the past,
so it cannot build history of last week. To stay honest the builder checks every step with
the same rules the API enforces - the transition table (`domain/lifecycle_rules.py`),
reasons and resolution notes, the completion photo and note, "no work while an estimate
waits for the customer", estimate version order (the DB trigger checks it too), stock
never below zero (conditional UPDATE + CHECK), no overlapping visits (EXCLUDE). A scenario
that breaks a rule fails the seed instead of producing impossible data.
"""

import hashlib
import io
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from typing import Any
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import seed_data
from app.domain import lifecycle_rules as rules
from app.domain import money
from app.domain.sla import WorkCalendar, instant_before
from app.models import (
    AssetServiceHistory,
    Assignment,
    AuditEvent,
    Estimate,
    EstimateLine,
    EvidenceFile,
    Feedback,
    InventoryItem,
    MaterialUsage,
    RequestStatusHistory,
    ServiceRequest,
    WorkNote,
)
from app.models.enums import (
    ACTIVE_ASSIGNMENT_STATUSES,
    AssignmentStatus,
    EstimateStatus,
    FileKind,
    NoteVisibility,
    Priority,
    RequestStatus,
    Role,
    SlaEventKind,
    VisitResponse,
)
from app.seeding.base import SeedRefs, parse_time, seed_uuid
from app.seeding.scenarios import (
    SCENARIOS,
    Ago,
    Answer,
    Est,
    Note,
    Scenario,
    Step,
    Used,
    Visit,
)
from app.services import maintenance, sla
from app.services.files import _write_atomically, upload_root

ROLE_OF = {
    "staff": Role.DISPATCHER,
    "admin": Role.ADMIN,
    "tech": Role.TECHNICIAN,
    "customer": Role.CUSTOMER,
}
# Who performs a move unless the scenario says otherwise.
DEFAULT_ACTOR = {
    RequestStatus.TRIAGED: "staff",
    RequestStatus.SCHEDULED: "staff",
    RequestStatus.ACCEPTED: "tech",
    RequestStatus.IN_PROGRESS: "tech",
    RequestStatus.BLOCKED: "tech",
    RequestStatus.COMPLETED: "tech",
    RequestStatus.CLOSED: "customer",
    RequestStatus.REOPENED: "customer",
    RequestStatus.CANCELED: "staff",
}
ASSIGNMENT_AFTER = {
    RequestStatus.ACCEPTED: AssignmentStatus.ACCEPTED,
    RequestStatus.IN_PROGRESS: AssignmentStatus.IN_PROGRESS,
    RequestStatus.BLOCKED: AssignmentStatus.BLOCKED,
    RequestStatus.COMPLETED: AssignmentStatus.COMPLETED,
    RequestStatus.CANCELED: AssignmentStatus.CANCELED,
}
ASSET_HISTORY_STATUSES = frozenset(
    {RequestStatus.COMPLETED, RequestStatus.REOPENED, RequestStatus.CLOSED, RequestStatus.CANCELED}
)
LABOR_RATE_TYIYN_PER_HOUR = 1_200_00  # 1 200 KGS per hour, demo tariff
SAFETY_GAP = timedelta(minutes=5)  # the last seeded event happens at least this long ago


class SeedScenarioError(RuntimeError):
    """A scenario describes something the API would never allow."""


def _category(sc: Scenario) -> dict[str, Any]:
    categories: list[dict[str, Any]] = seed_data.CATEGORIES  # plain data, mixed value types
    return next(c for c in categories if c["org"] == sc.org and c["name"] == sc.category)


def _occupies(a: Assignment | None) -> bool:
    """Is this visit still occupying the technician (SCHED-03 active statuses)?"""
    return a is not None and a.status in {s.value for s in ACTIVE_ASSIGNMENT_STATUSES}


# Reasons used when a scenario does not give its own (the API requires one there).
DEFAULT_REASON = {
    ("IN_PROGRESS", "BLOCKED"): "Waiting for a spare part from the supplier.",
    ("COMPLETED", "REOPENED"): "The problem came back the next day.",
    ("TRIAGED", "CANCELED"): "Duplicate of another request.",
    ("SCHEDULED", "CANCELED"): "The customer solved it on their own.",
    ("SUBMITTED", "CANCELED"): "Created by mistake.",
    ("COMPLETED", "CLOSED"): "Customer confirmed by phone.",
}
DEFAULT_COMPLETION_NOTE = "Work finished, tested together with the customer, area cleaned."
DEFAULT_RESOLUTION_NOTE = "The spare part arrived, continuing the work."


# --- calendar helpers ----------------------------------------------------------------------


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _hash(*parts: object) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()


def demo_png(label: str, seed: str) -> bytes:
    """A small, real PNG (verified by Pillow on download like any upload)."""
    digest = hashlib.sha256(seed.encode()).digest()
    img = Image.new("RGB", (320, 240), (digest[0], digest[1], digest[2]))
    draw = ImageDraw.Draw(img)
    draw.rectangle((16, 16, 304, 224), outline=(255, 255, 255), width=3)
    draw.text((28, 110), label[:40], fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@dataclass
class OrgClock:
    """Working days and technician hours of one org, for placing demo visits."""

    org_key: str
    zone: ZoneInfo
    cal: WorkCalendar
    now: datetime

    @property
    def today(self) -> date:
        return self.now.astimezone(self.zone).date()

    def is_workday(self, day: date) -> bool:
        return day not in self.cal.holidays and bool(self.cal.weekly.get(day.weekday()))

    def workday(self, offset: int) -> date:
        """`offset` working days from today (0 = today, even on a day off)."""
        day, step, left = self.today, (1 if offset > 0 else -1), abs(offset)
        while left:
            day += timedelta(days=step)
            if self.is_workday(day):
                left -= 1
        return day

    def at(self, day: date, hhmm: str) -> datetime:
        return datetime.combine(day, parse_time(hhmm), tzinfo=self.zone).astimezone(UTC)


@dataclass
class Allocator:
    """Free visit slots per technician: availability, time off, holidays, no overlap."""

    busy: dict[uuid.UUID, list[tuple[datetime, datetime]]] = field(default_factory=dict)

    def _windows(self, clock: OrgClock, user_key: str, day: date) -> list[tuple[time, time]]:
        if day in clock.cal.holidays:
            return []
        for u, o, d1, d2, _ in seed_data.TECHNICIAN_TIME_OFF:
            if (u, o) == (user_key, clock.org_key) and d1 <= day.isoformat() <= d2:
                return []
        weekly = next(
            (
                rows
                for u, o, rows in seed_data.TECHNICIAN_AVAILABILITY
                if (u, o) == (user_key, clock.org_key)
            ),
            seed_data.WORKING_HOURS,
        )
        return [(parse_time(s), parse_time(e)) for wd, s, e in weekly if wd == day.weekday()]

    def free(self, tech_id: uuid.UUID, start: datetime, end: datetime) -> bool:
        return all(end <= s or start >= e for s, e in self.busy.get(tech_id, []))

    def take(self, tech_id: uuid.UUID, start: datetime, end: datetime) -> None:
        if not self.free(tech_id, start, end):
            raise SeedScenarioError(f"visit {start}..{end} overlaps another visit")
        self.busy.setdefault(tech_id, []).append((start, end))

    def find(
        self,
        clock: OrgClock,
        user_key: str,
        tech_id: uuid.UUID,
        days: list[date],
        minutes: int,
        *,
        not_before: datetime,
        prefer: str | None,
    ) -> tuple[datetime, datetime] | None:
        """First free slot on the first possible day of `days`, or None."""
        length = timedelta(minutes=minutes)
        for day in days:
            for w_start, w_end in self._windows(clock, user_key, day):
                window_start = clock.at(day, w_start.strftime("%H:%M"))
                window_end = clock.at(day, w_end.strftime("%H:%M"))
                start = max(clock.at(day, prefer), window_start) if prefer else window_start
                while start + length <= window_end:
                    if start >= not_before and self.free(tech_id, start, start + length):
                        return start, start + length
                    start += timedelta(minutes=30)
        return None


# --- one request -----------------------------------------------------------------------------


@dataclass
class Event:
    status: RequestStatus
    by: str
    reason: str | None
    note: str | None
    visit: int | None  # index of the visit this move belongs to
    at: datetime | None = None


class RequestBuilder:
    """Replays one scenario. Every write goes through the helpers below."""

    def __init__(self, seeder: "RequestSeeder", sc: Scenario) -> None:
        self.s = seeder
        self.sc = sc
        self.refs = seeder.refs
        self.db = seeder.db
        self.clock = seeder.clocks[sc.org]
        self.org_id = self.refs.org_ids[sc.org]
        self.req_id = seed_uuid("request", sc.key)
        self._n = 0
        prop = next(p for p in seed_data.PROPERTIES if p["key"] == sc.prop)
        if prop["org"] != sc.org:
            raise SeedScenarioError(f"{sc.key}: property of another org")
        self.customer_key = str(prop["customer"])
        self.status = RequestStatus.SUBMITTED
        self.assignment: Assignment | None = None
        self.visits: list[tuple[str, uuid.UUID, datetime, datetime]] = []
        self.current_estimate: Estimate | None = None  # current sent version
        self.version = 0
        self.photo_since: datetime | None = None
        self.req: ServiceRequest | None = None
        self.draft: Estimate | None = None

    # ids and actors
    def rid(self) -> uuid.UUID:
        self._n += 1
        return seed_uuid("seed-row", f"{self.sc.key}:{self._n}")

    def user(self, by: str, visit: int | None = None) -> uuid.UUID:
        if by == "customer":
            return self.refs.user_ids[self.customer_key]
        if by == "tech":
            if visit is None or visit >= len(self.visits):
                raise SeedScenarioError(f"{self.sc.key}: technician step without a visit")
            return self.refs.user_ids[self.visits[visit][0]]
        role = Role.ADMIN if by == "admin" else Role.DISPATCHER
        return self.refs.user_ids[self.refs.first_with_role(self.sc.org, role)]

    def audit(
        self,
        at: datetime,
        actor: uuid.UUID,
        action: str,
        object_type: str,
        object_id: uuid.UUID,
        before: dict[str, Any] | None,
        after: dict[str, Any] | None,
    ) -> None:
        self.db.add(
            AuditEvent(
                id=self.rid(),
                organization_id=self.org_id,
                actor_user_id=actor,
                action=action,
                object_type=object_type,
                object_id=str(object_id),
                before=before,
                after=after,
                request_id="demo-seed",
                created_at=at,
            )
        )

    def asset_history(self, at: datetime, actor: uuid.UUID, event_type: str, summary: str) -> None:
        if self.sc.asset is None:
            return
        self.db.add(
            AssetServiceHistory(
                id=self.rid(),
                organization_id=self.org_id,
                asset_id=self.refs.asset_ids[self.sc.asset],
                request_id=self.req_id,
                event_type=event_type,
                summary=summary,
                actor_user_id=actor,
                occurred_at=at,
            )
        )

    # --- planning ------------------------------------------------------------------------

    def created_at(self) -> datetime:
        c = self.sc.created
        if isinstance(c, Used):
            at = instant_before(self.clock.cal, self.clock.now, timedelta(hours=c.hours))
            if at is None:
                raise SeedScenarioError(f"{self.sc.key}: no working time to go back")
            return at.replace(microsecond=0)
        return self.clock.at(self.clock.workday(-c.days), c.at)

    def plan_visits(self, created: datetime) -> None:
        not_before = created + timedelta(hours=1)
        for v in self.sc.visits:
            minutes = v.minutes or self.s.duration(self.sc)
            if v.day == "today":
                user_key = v.tech or self.s.pick_techs(self.sc)[0]
                tech_id = self.refs.tech_ids[(user_key, self.sc.org)]
                start, end = self.s.today_slot(self.clock, minutes)
            else:
                user_key, tech_id, start, end = self.place(v, minutes, not_before)
            self.s.alloc.take(tech_id, start, end)
            self.s.count_visit(user_key, self.sc.org)
            self.visits.append((user_key, tech_id, start, end))
            not_before = end + timedelta(hours=1)
        self.s.visits_by_key[self.sc.key] = [(s, e) for _, _, s, e in self.visits]

    def place(
        self, v: Visit, minutes: int, not_before: datetime
    ) -> tuple[str, uuid.UUID, datetime, datetime]:
        """A real slot near `v.day`: the wanted day first, then the nearest other days
        (a past visit stays between creation and yesterday, a future one after today), the
        named technician or else every qualified one, least busy first."""
        assert isinstance(v.day, int)  # noqa: S101 - "today" is handled by the caller
        wanted = self.clock.workday(v.day)
        today = self.clock.today
        if v.day < 0:
            first = max(not_before.astimezone(self.clock.zone).date(), wanted - timedelta(30))
            pool = [first + timedelta(d) for d in range((today - first).days)]
        else:
            pool = [today + timedelta(d) for d in range(1, 45)]
        days = sorted(pool, key=lambda d: (abs((d - wanted).days), d))
        for user_key in [v.tech] if v.tech else self.s.pick_techs(self.sc):
            tech_id = self.refs.tech_ids[(user_key, self.sc.org)]
            slot = self.s.alloc.find(
                self.clock, user_key, tech_id, days, minutes, not_before=not_before, prefer=v.start
            )
            if slot is not None:
                return user_key, tech_id, slot[0], slot[1]
        raise SeedScenarioError(f"{self.sc.key}: no free visit slot near {wanted}")

    def plan_events(self, created: datetime) -> list[Event]:
        events: list[Event] = []
        visit = -1
        prev = RequestStatus.SUBMITTED
        for raw in self.sc.path:
            step = raw if isinstance(raw, Step) else Step(raw)
            to = RequestStatus(step.to)
            if to == RequestStatus.SCHEDULED:
                visit += 1
            by = step.by or DEFAULT_ACTOR[to]
            ev = Event(to, by, step.reason, step.note, visit if visit >= 0 else None)
            if to == RequestStatus.IN_PROGRESS and prev == RequestStatus.ACCEPTED:
                ev.at = self.visits[visit][2]
            if to == RequestStatus.COMPLETED:
                ev.at = self.visits[visit][3]
            events.append(ev)
            prev = to
        # Free events are spread evenly between the anchored ones (visit start/end).
        latest = self.clock.now - SAFETY_GAP
        lo: datetime = created
        pending: list[Event] = []
        for ev in [*events, None]:
            if ev is not None and ev.at is None:
                pending.append(ev)
                continue
            hi: datetime = min(lo + timedelta(days=2), latest)
            if ev is not None and ev.at is not None:
                hi = ev.at
            if pending:
                if hi <= lo:
                    raise SeedScenarioError(f"{self.sc.key}: no room for {pending[0].status}")
                for i, p in enumerate(pending, 1):
                    p.at = (lo + (hi - lo) * i / (len(pending) + 1)).replace(microsecond=0)
            pending = []
            if ev is not None and ev.at is not None:
                lo = ev.at
        times = [created, *[e.at for e in events if e.at is not None]]
        if any(b <= a for a, b in pairwise(times)) or times[-1] > latest:
            raise SeedScenarioError(f"{self.sc.key}: events are not in order before now")
        return events

    # --- writing ---------------------------------------------------------------------------

    def create(self, at: datetime) -> ServiceRequest:
        sc = self.sc
        Priority(sc.priority)
        cust = self.user("customer")
        preferred_start = preferred_end = None
        if sc.preferred_like is not None:
            preferred_start, preferred_end = self.s.visits_by_key[sc.preferred_like][0]
        req = ServiceRequest(
            id=self.req_id,
            organization_id=self.org_id,
            title=sc.title,
            description=sc.description,
            category_id=self.refs.category_ids[(sc.org, sc.category)],
            property_id=self.refs.property_ids[sc.prop],
            asset_id=self.refs.asset_ids[sc.asset] if sc.asset else None,
            priority=sc.priority,
            status=RequestStatus.SUBMITTED.value,
            customer_membership_id=self.refs.membership_ids[(self.customer_key, sc.org)],
            created_by_user_id=cust,
            preferred_start_at=preferred_start,
            preferred_end_at=preferred_end,
            created_at=at,
        )
        self.db.add(req)
        self.db.flush()
        self.db.add(
            RequestStatusHistory(
                id=self.rid(),
                organization_id=self.org_id,
                request_id=req.id,
                from_status=None,
                to_status=RequestStatus.SUBMITTED.value,
                actor_user_id=cust,
                created_at=at,
            )
        )
        self.audit(
            at,
            cust,
            "request.created",
            "service_request",
            req.id,
            None,
            {"title": sc.title, "priority": sc.priority, "status": "SUBMITTED"},
        )
        self.asset_history(at, cust, "REQUEST_SUBMITTED", sc.title)
        sla.record(
            self.db,
            req,
            SlaEventKind.STARTED,
            actor_user_id=cust,
            at=at,
            priority=Priority(sc.priority),
        )
        self.req = req
        return req

    def move(self, ev: Event) -> None:
        req = self.req
        if req is None or ev.at is None:
            raise SeedScenarioError("request not created")
        frm, to, at = self.status, ev.status, ev.at
        role = ROLE_OF[ev.by]
        if not rules.can_transition(frm.value, to.value, role.value):
            raise SeedScenarioError(f"{self.sc.key}: {role} may not move {frm} -> {to}")
        reason = ev.reason
        if rules.reason_required(frm.value, to.value, role.value) and not reason:
            reason = DEFAULT_REASON[(frm.value, to.value)]
        note = ev.note
        if (frm.value, to.value) in rules.NOTE_REQUIRED and not note:
            note = DEFAULT_RESOLUTION_NOTE
        if to == RequestStatus.COMPLETED and not note:
            note = DEFAULT_COMPLETION_NOTE
        actor = self.user(ev.by, ev.visit)

        if to == RequestStatus.SCHEDULED:
            self.schedule(ev, actor)
        else:
            if to == RequestStatus.IN_PROGRESS and frm == RequestStatus.ACCEPTED:
                est = self.current_estimate
                if est is not None and est.status in (
                    EstimateStatus.AWAITING_APPROVAL,
                    EstimateStatus.REJECTED,
                ):
                    raise SeedScenarioError(f"{self.sc.key}: work starts before approval")
            if to == RequestStatus.COMPLETED:
                if not note or len(note.strip()) < 20:
                    raise SeedScenarioError(f"{self.sc.key}: completion note < 20 chars")
                if self.photo_since is None:
                    raise SeedScenarioError(f"{self.sc.key}: completion without a photo")
            # Like the API: only the active visit changes with the request (LIFE-03).
            a = self.assignment if _occupies(self.assignment) else None
            if role == Role.TECHNICIAN and a is None:
                raise SeedScenarioError(f"{self.sc.key}: technician without an active visit")
            if a is not None:
                if to == RequestStatus.TRIAGED:
                    a.status = (
                        AssignmentStatus.DECLINED.value
                        if role == Role.TECHNICIAN
                        else AssignmentStatus.UNASSIGNED.value
                    )
                    a.ended_reason = reason
                elif to in ASSIGNMENT_AFTER:
                    a.status = ASSIGNMENT_AFTER[to].value
                    if to == RequestStatus.CANCELED:
                        a.ended_reason = reason
            req.status = to.value
            if to == RequestStatus.COMPLETED:
                req.completed_at = at
            if to == RequestStatus.CLOSED:
                req.closed_at = at
            self.db.add(
                RequestStatusHistory(
                    id=self.rid(),
                    organization_id=self.org_id,
                    request_id=req.id,
                    from_status=frm.value,
                    to_status=to.value,
                    actor_user_id=actor,
                    reason=reason,
                    note=note,
                    created_at=at,
                )
            )
            self.audit(
                at,
                actor,
                "request.transition",
                "service_request",
                req.id,
                {"status": frm.value},
                {"status": to.value, "reason": reason},
            )
            if to in (RequestStatus.COMPLETED, RequestStatus.CANCELED):
                kind: SlaEventKind | None = SlaEventKind.STOPPED
            elif frm == RequestStatus.COMPLETED and to == RequestStatus.REOPENED:
                kind = SlaEventKind.REOPENED
            else:
                kind = None
            if kind is not None:
                sla.record(
                    self.db,
                    req,
                    kind,
                    actor_user_id=actor,
                    at=at,
                    details={"from_status": frm.value, "to_status": to.value},
                )
            if to in ASSET_HISTORY_STATUSES:
                summary = f"{req.title}: {frm.value} -> {to.value}"
                if reason:
                    summary += f" ({reason})"
                self.asset_history(at, actor, f"REQUEST_{to.value}", summary)
        self.status = to
        self.db.flush()

    def schedule(self, ev: Event, actor: uuid.UUID) -> None:
        req = self.req
        if req is None or ev.at is None or ev.visit is None:
            raise SeedScenarioError("schedule without a visit")
        _, tech_id, start, end = self.visits[ev.visit]
        a = Assignment(
            id=self.rid(),
            organization_id=self.org_id,
            request_id=req.id,
            technician_id=tech_id,
            start_at=start,
            end_at=end,
            timezone=str(self.clock.zone),
            status=AssignmentStatus.SCHEDULED.value,
            assigned_by_user_id=actor,
            created_at=ev.at,
        )
        self.db.add(a)
        req.status = RequestStatus.SCHEDULED.value
        self.db.add(
            RequestStatusHistory(
                id=self.rid(),
                organization_id=self.org_id,
                request_id=req.id,
                from_status=self.status.value,
                to_status=RequestStatus.SCHEDULED.value,
                actor_user_id=actor,
                created_at=ev.at,
            )
        )
        self.db.flush()
        snapshot = {
            "assignment_id": str(a.id),
            "technician_id": str(tech_id),
            "start_at": start.isoformat(),
            "end_at": end.isoformat(),
            "status": a.status,
        }
        self.audit(ev.at, actor, "assignment.created", "assignment", a.id, None, snapshot)
        self.assignment = a
        self.photo_since = None

    # extras: estimates, notes, photos, materials, feedback

    def estimate_actions(self, est: Est) -> list[Callable[[datetime], None]]:
        actions: list[Callable[[datetime], None]] = []
        for i, outcome in enumerate(est.outcomes):
            if outcome == "DRAFT" and i != len(est.outcomes) - 1:
                raise SeedScenarioError(f"{self.sc.key}: only the last version can be a draft")
            actions.append(lambda at, est=est: self.estimate_create(at, est))
            if outcome == "DRAFT":
                continue
            actions.append(self.estimate_submit)
            if outcome in ("APPROVED", "REJECTED"):
                actions.append(lambda at, o=outcome: self.estimate_decide(at, o))
        return actions

    def estimate_create(self, at: datetime, est: Est) -> None:
        req = self.req
        if req is None or self.status in (
            RequestStatus.COMPLETED,
            RequestStatus.CLOSED,
            RequestStatus.CANCELED,
        ):
            raise SeedScenarioError(f"{self.sc.key}: estimate on a finished request")
        self.version += 1
        lines = []
        for code, qty in est.lines:
            item = self.db.get(InventoryItem, self.refs.item_ids[(self.sc.org, code)])
            if item is None:
                raise SeedScenarioError(f"unknown item {code}")
            lines.append((item, qty, money.line_total(qty, item.unit_price_tyiyn)))
        minutes = est.labor_minutes + 30 * (self.version - 1)
        labor = money.labor_cost(minutes, LABOR_RATE_TYIYN_PER_HOUR)
        materials = sum(t for _, _, t in lines)
        e = Estimate(
            id=self.rid(),
            organization_id=self.org_id,
            request_id=req.id,
            version=self.version,
            status=EstimateStatus.DRAFT.value,
            labor_minutes=minutes,
            labor_rate_tyiyn_per_hour=LABOR_RATE_TYIYN_PER_HOUR,
            labor_total_tyiyn=labor,
            materials_total_tyiyn=materials,
            total_tyiyn=labor + materials,
            created_by_user_id=self.user("staff"),
            created_at=at,
        )
        self.db.add(e)
        self.db.flush()
        for item, qty, total in lines:
            self.db.add(
                EstimateLine(
                    id=self.rid(),
                    organization_id=self.org_id,
                    estimate_id=e.id,
                    inventory_item_id=item.id,
                    description=item.name,
                    quantity=qty,
                    unit_price_tyiyn=item.unit_price_tyiyn,
                    line_total_tyiyn=total,
                    created_at=at,
                )
            )
        self.db.flush()
        self.audit(
            at,
            self.user("staff"),
            "estimate.created",
            "estimate",
            e.id,
            None,
            {"version": e.version, "total_tyiyn": e.total_tyiyn},
        )
        self.draft = e

    def estimate_submit(self, at: datetime) -> None:
        req, e, prev = self.req, self.draft, self.current_estimate
        if req is None or e is None:
            raise SeedScenarioError("no request")
        if prev is not None:
            prev.status = EstimateStatus.SUPERSEDED.value
            self.db.flush()
            self.audit(
                at,
                self.user("staff"),
                "estimate.superseded",
                "estimate",
                prev.id,
                {"version": prev.version},
                {"status": "SUPERSEDED", "by_estimate_id": str(e.id)},
            )
        e.supersedes_id = prev.id if prev is not None else None
        e.status = EstimateStatus.AWAITING_APPROVAL.value
        e.submitted_at = at
        self.db.flush()
        self.current_estimate = e
        self.audit(
            at,
            self.user("staff"),
            "estimate.submitted",
            "estimate",
            e.id,
            {"status": "DRAFT"},
            {"status": e.status, "version": e.version, "total_tyiyn": e.total_tyiyn},
        )
        self.sync_pause(at, self.user("staff"))

    def estimate_decide(self, at: datetime, outcome: str) -> None:
        e = self.current_estimate
        if e is None or e.status != EstimateStatus.AWAITING_APPROVAL:
            raise SeedScenarioError(f"{self.sc.key}: decision without a waiting estimate")
        cust = self.user("customer")
        e.status = outcome
        e.decided_by_user_id = cust
        e.decided_at = at
        if outcome == "REJECTED":
            e.rejection_reason = "The price is too high, please offer a cheaper option."
        self.db.flush()
        self.audit(
            at,
            cust,
            "estimate.decision",
            "estimate",
            e.id,
            {"status": "AWAITING_APPROVAL"},
            {"status": outcome, "version": e.version},
        )
        self.sync_pause(at, cust)

    def sync_pause(self, at: datetime, actor: uuid.UUID) -> None:
        req = self.req
        if req is None:
            raise SeedScenarioError("no request")
        awaiting = (
            self.current_estimate is not None
            and self.current_estimate.status == EstimateStatus.AWAITING_APPROVAL
        )
        paused = req.sla_paused_at is not None
        if awaiting and not paused:
            sla.record(self.db, req, SlaEventKind.PAUSED, actor_user_id=actor, at=at)
        elif not awaiting and paused:
            sla.record(self.db, req, SlaEventKind.RESUMED, actor_user_id=actor, at=at)

    def add_note(self, at: datetime, note: Note, visit: int | None) -> None:
        if note.by == "customer" and note.visibility != NoteVisibility.PUBLIC.value:
            raise SeedScenarioError(f"{self.sc.key}: customers write public notes only")
        author = self.user(note.by, visit)
        ccid = self.rid()
        self.db.add(
            WorkNote(
                id=self.rid(),
                organization_id=self.org_id,
                request_id=self.req_id,
                author_user_id=author,
                visibility=note.visibility,
                body=note.body,
                client_command_id=ccid,
                payload_hash=_hash(note.visibility, note.body),
                created_at=at,
            )
        )
        self.audit(
            at, author, "note.created", "work_note", ccid, None, {"visibility": note.visibility}
        )

    def add_photo(self, at: datetime, kind: FileKind, visit: int | None) -> None:
        by = "customer" if kind == FileKind.REQUEST else "tech"
        uploader = self.user(by, visit)
        file_id = self.rid()
        label = f"{self.sc.title} ({kind.value.lower()})"
        data = demo_png(label, f"{self.sc.key}:{file_id}")
        storage_name = f"{file_id}.png"
        directory = upload_root() / str(self.org_id)
        if not (directory / storage_name).exists():
            _write_atomically(directory, storage_name, data)
        self.db.add(
            EvidenceFile(
                id=file_id,
                organization_id=self.org_id,
                request_id=self.req_id,
                kind=kind.value,
                uploaded_by_user_id=uploader,
                storage_name=storage_name,
                original_name=f"{kind.value.lower()}-photo.png",
                content_type="image/png",
                size_bytes=len(data),
                width=320,
                height=240,
                client_command_id=self.rid(),
                payload_hash=hashlib.sha256(data).hexdigest(),
                created_at=at,
            )
        )
        after = {"kind": kind.value}
        self.audit(at, uploader, "file.uploaded", "evidence_file", file_id, None, after)
        if kind == FileKind.EVIDENCE:
            self.photo_since = at

    def use_material(self, at: datetime, code: str, qty: int, visit: int | None) -> None:
        if self.status != RequestStatus.IN_PROGRESS or visit is None:
            raise SeedScenarioError(f"{self.sc.key}: write-off outside IN_PROGRESS")
        item_id = self.refs.item_ids[(self.sc.org, code)]
        price = self.db.scalar(
            update(InventoryItem)
            .where(InventoryItem.id == item_id, InventoryItem.on_hand >= qty)
            .values(on_hand=InventoryItem.on_hand - qty)
            .returning(InventoryItem.unit_price_tyiyn)
        )
        if price is None:
            raise SeedScenarioError(f"{self.sc.key}: not enough {code} in stock")
        tech_user = self.user("tech", visit)
        usage_id = self.rid()
        self.db.add(
            MaterialUsage(
                id=usage_id,
                organization_id=self.org_id,
                request_id=self.req_id,
                item_id=item_id,
                technician_id=self.visits[visit][1],
                quantity=qty,
                unit_price_tyiyn=price,
                total_tyiyn=money.line_total(qty, price),
                client_command_id=self.rid(),
                payload_hash=_hash(item_id, qty),
                created_by_user_id=tech_user,
                created_at=at,
            )
        )
        self.audit(
            at, tech_user, "material.used", "material_usage", usage_id, None, {"quantity": qty}
        )

    def add_feedback(self, at: datetime) -> None:
        if self.sc.feedback is None:
            return
        rating, comment = self.sc.feedback
        self.db.add(
            Feedback(
                id=self.rid(),
                organization_id=self.org_id,
                request_id=self.req_id,
                customer_membership_id=self.refs.membership_ids[(self.customer_key, self.sc.org)],
                rating=rating,
                comment=comment,
                created_at=at,
            )
        )

    def answer_visit(self, at: datetime, answer: Answer) -> None:
        """Phase 14: the customer's answer, stored like `visit_response.respond` does."""
        req, a = self.req, self.assignment
        if req is None or a is None or a.status not in ("SCHEDULED", "ACCEPTED"):
            raise SeedScenarioError(f"{self.sc.key}: an answer needs a planned visit")
        response = VisitResponse(answer.response)
        start = end = None
        if response is VisitResponse.CANNOT_ATTEND:
            if answer.day is None or answer.start is None or answer.end is None:
                raise SeedScenarioError(f"{self.sc.key}: CANNOT_ATTEND needs a window")
            day = self.clock.workday(answer.day)
            start, end = self.clock.at(day, answer.start), self.clock.at(day, answer.end)
        before = {
            "assignment_id": str(a.id),
            "response": None,
            "preferred_start_at": _iso(req.preferred_start_at),
            "preferred_end_at": _iso(req.preferred_end_at),
        }
        a.customer_response = response.value
        a.customer_response_at = at
        a.customer_response_comment = answer.comment
        a.customer_window_start_at = start
        a.customer_window_end_at = end
        if start is not None:
            req.preferred_start_at, req.preferred_end_at = start, end
        self.audit(
            at,
            self.user("customer"),
            "visit.confirmed" if response is VisitResponse.CONFIRMED else "visit.cannot_attend",
            "assignment",
            a.id,
            before,
            {
                "assignment_id": str(a.id),
                "request_id": str(req.id),
                "response": response.value,
                "window_start_at": _iso(start),
                "window_end_at": _iso(end),
                "comment": answer.comment,
                "visit_start_at": a.start_at.isoformat(),
                "visit_end_at": a.end_at.isoformat(),
                "preferred_start_at": _iso(req.preferred_start_at),
                "preferred_end_at": _iso(req.preferred_end_at),
            },
        )
        self.db.flush()

    # --- the whole story -----------------------------------------------------------------------

    def build(self) -> None:
        created = self.created_at()
        self.plan_visits(created)
        events = self.plan_events(created)

        # Extras happen between two moves: gap i = after event i (-1 = after creation).
        extras: dict[int, list[Callable[[datetime], None]]] = {}

        def gap_after(status: str) -> int:
            for i, ev in enumerate(events):
                if ev.status.value == status:
                    return i
            if status == RequestStatus.SUBMITTED.value:
                return -1
            raise SeedScenarioError(f"{self.sc.key}: no {status} step for an extra")

        def visit_of(gap: int) -> int | None:
            return events[gap].visit if gap >= 0 else None

        sc = self.sc
        if sc.request_photo:
            extras.setdefault(-1, []).append(lambda at: self.add_photo(at, FileKind.REQUEST, None))
        if sc.estimate is not None:
            extras.setdefault(gap_after(sc.estimate.after), []).extend(
                self.estimate_actions(sc.estimate)
            )
        for note in sc.notes:
            g = gap_after(note.after)
            extras.setdefault(g, []).append(
                lambda at, n=note, g=g: self.add_note(at, n, visit_of(g))
            )
        for i, ev in enumerate(events):
            if (
                ev.status == RequestStatus.IN_PROGRESS
                and sc.materials
                and i == gap_after("IN_PROGRESS")
            ):
                for code, qty in sc.materials:
                    extras.setdefault(i, []).append(
                        lambda at, c=code, q=qty, v=ev.visit: self.use_material(at, c, q, v)
                    )
            nxt = events[i + 1] if i + 1 < len(events) else None
            if nxt is not None and nxt.status == RequestStatus.COMPLETED:
                extras.setdefault(i, []).append(
                    lambda at, v=nxt.visit: self.add_photo(at, FileKind.EVIDENCE, v)
                )
            if ev.status == RequestStatus.CLOSED and sc.feedback is not None:
                extras.setdefault(i, []).append(self.add_feedback)
        if sc.answer is not None:
            # After the last move: the answer belongs to the visit that is planned now.
            extras.setdefault(len(events) - 1, []).append(
                lambda at, a=sc.answer: self.answer_visit(at, a)
            )

        self.create(created)
        latest = self.clock.now - SAFETY_GAP
        prev_at = created
        for gap in range(-1, len(events)):
            if gap >= 0:
                self.move(events[gap])
                prev_at = events[gap].at or prev_at
            actions = extras.get(gap, [])
            if not actions:
                continue
            nxt_at = events[gap + 1].at if gap + 1 < len(events) else None
            hi = nxt_at if nxt_at is not None else min(prev_at + timedelta(days=1), latest)
            if hi <= prev_at:
                raise SeedScenarioError(f"{self.sc.key}: no room for extras after gap {gap}")
            for k, action in enumerate(actions, 1):
                at = prev_at + (hi - prev_at) * k / (len(actions) + 1)
                action(at.replace(microsecond=0))
        self.db.flush()


# --- all requests ------------------------------------------------------------------------------


class RequestSeeder:
    def __init__(self, db: Session, refs: SeedRefs, now: datetime) -> None:
        self.db = db
        self.refs = refs
        self.now = now
        self.alloc = Allocator()
        self.visits_by_key: dict[str, list[tuple[datetime, datetime]]] = {}
        self.load: dict[tuple[str, str], int] = {}
        self.clocks = {
            key: OrgClock(key, ZoneInfo(tz), sla.load_calendar(db, refs.org_ids[key]), now)
            for key, tz in refs.org_tz.items()
        }
        # Visits already in the database (an earlier seed run, or edits in the demo).
        for tech_id, start, end in db.execute(
            select(Assignment.technician_id, Assignment.start_at, Assignment.end_at)
        ):
            self.alloc.busy.setdefault(tech_id, []).append((start, end))

    def duration(self, sc: Scenario) -> int:
        return int(_category(sc)["duration_minutes"])

    def pick_techs(self, sc: Scenario) -> list[str]:
        """Technicians of the org with every required skill, least busy first."""
        needed = set(_category(sc)["skills"])
        able = [
            u
            for u, o, skills in seed_data.TECHNICIAN_SKILLS
            if o == sc.org and needed <= set(skills)
        ]
        if not able:
            raise SeedScenarioError(f"{sc.key}: nobody has the skills {needed}")
        return sorted(able, key=lambda u: (self.load.get((u, sc.org), 0), able.index(u)))

    def count_visit(self, user_key: str, org_key: str) -> None:
        self.load[(user_key, org_key)] = self.load.get((user_key, org_key), 0) + 1

    def today_slot(self, clock: OrgClock, minutes: int) -> tuple[datetime, datetime]:
        """Today, from the next full hour (at least 30 minutes ahead) inside 09:00-18:00;
        16:00 if that is already too late. Used for the technician's demo visit."""
        local_now = clock.now.astimezone(clock.zone)
        nxt = (local_now + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)
        nxt += timedelta(hours=1)
        start_local = max(nxt, local_now.replace(hour=9, minute=0, second=0, microsecond=0))
        latest = local_now.replace(hour=18, minute=0, second=0, microsecond=0) - timedelta(
            minutes=minutes
        )
        if start_local > latest:
            start_local = local_now.replace(hour=16, minute=0, second=0, microsecond=0)
        start = start_local.astimezone(UTC)
        return start, start + timedelta(minutes=minutes)

    def run(self) -> dict[str, int]:
        created = 0
        for sc in SCENARIOS:
            req_id = seed_uuid("request", sc.key)
            # A query, not `db.get`: the identity map may hold rows that no longer exist.
            if self.db.scalar(select(ServiceRequest.id).where(ServiceRequest.id == req_id)):
                continue  # already seeded (SEED-04)
            RequestBuilder(self, sc).build()
            created += 1
        # Planned maintenance (PM-02): the real generator creates the occurrences of last
        # week and earlier; newer ones stay due for a live `pm-generate` in the demo.
        pm_created = 0
        for key, org_id in self.refs.org_ids.items():
            as_of = self.clocks[key].today - timedelta(days=7)
            pm_created += maintenance.generate_org(self.db, org_id, as_of).created
        self.db.flush()
        # SLA caches at the seed moment + one escalation per overdue request (SLA-06).
        escalated = 0
        for key, org_id in self.refs.org_ids.items():
            cal = self.clocks[key].cal
            for req in self.db.scalars(
                select(ServiceRequest).where(ServiceRequest.organization_id == org_id)
            ):
                sla.refresh(self.db, req, cal=cal, now=self.now)
            self.db.flush()
            escalated += sla.scan_org(self.db, org_id, self.now).escalated
        return {
            "requests_created": created,
            "pm_requests_created": pm_created,
            "escalated": escalated,
        }


def seed_requests(db: Session, refs: SeedRefs, *, now: datetime | None = None) -> dict[str, int]:
    """Create the demo requests that do not exist yet. Flushes, never commits."""
    moment = (now or datetime.now(UTC)).astimezone(UTC).replace(microsecond=0)
    return RequestSeeder(db, refs, moment).run()


__all__ = ["Ago", "SeedScenarioError", "seed_requests"]
