"""Smart Slot Finder (the original feature, WEB-09): the best visit times for a request.

Pure functions, no database. The caller (`services/scheduling.py`) loads technicians,
their weekly availability, time off and active visits, and re-checks every suggestion with
the same rule set the assignment endpoint uses (`scheduling.evaluate`), passed in as
`accept`.

How it works:
1. For each of the next `days` local days of the organization and every availability
   interval of the technician on that weekday, the occupied time (active visits and time
   off) is turned into local minutes and the free windows are found with the author's
   `free_slots()` from `domain/slots.py` (half-open intervals [start, end)).
2. Inside every free window, starts are tried on a 30-minute grid (:00 / :30 local time);
   a start in the past or a visit that does not fit is skipped.
3. Ranking (best first): the whole visit inside the customer's preferred window >
   ends before the SLA deadline > less loaded technician that day > earlier start
   (> name, for a stable order).
4. At most one suggestion per technician, so the dispatcher sees a real choice; if fewer
   technicians fit, the list is topped up with further slots of the same technicians.
"""

import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.domain.slots import free_slots, overlaps

MINUTES_PER_DAY = 24 * 60

# Machine-readable reasons of one suggestion.
IN_PREFERRED_WINDOW = "IN_PREFERRED_WINDOW"
OUTSIDE_PREFERRED_WINDOW = "OUTSIDE_PREFERRED_WINDOW"
NO_PREFERRED_WINDOW = "NO_PREFERRED_WINDOW"
BEFORE_SLA_DUE = "BEFORE_SLA_DUE"
AFTER_SLA_DUE = "AFTER_SLA_DUE"
NO_SLA_DUE = "NO_SLA_DUE"
LEAST_LOADED = "LEAST_LOADED"
EARLIEST = "EARLIEST"

Interval = tuple[datetime, datetime]  # UTC instants, half-open [start, end)


@dataclass(frozen=True)
class TechInput:
    """One technician who is active and has every skill the category requires."""

    id: uuid.UUID
    name: str
    weekly: Sequence[tuple[int, int, int]]  # (weekday 0=Monday, start_min, end_min), local
    time_off: Sequence[Interval] = ()
    visits: Sequence[Interval] = ()  # active assignments


@dataclass(frozen=True)
class SlotQuery:
    now: datetime  # aware
    timezone: str  # IANA timezone of the organization
    duration_minutes: int
    preferred_start: datetime | None = None
    preferred_end: datetime | None = None
    sla_due_at: datetime | None = None
    days: int = 7
    step_minutes: int = 30


@dataclass(frozen=True)
class Suggestion:
    technician_id: uuid.UUID
    technician_name: str
    start_at: datetime  # UTC
    end_at: datetime  # UTC
    local_day: date
    in_preferred_window: bool | None  # None: the customer gave no window
    sla_margin_minutes: int | None  # minutes from the visit end to the deadline; None: no SLA
    load_minutes_day: int  # minutes of active visits of the technician that local day
    available_minutes_day: int  # minutes of availability of the technician that local day
    reasons: list[str] = field(default_factory=list)

    @property
    def ends_before_sla(self) -> bool:
        return self.sla_margin_minutes is None or self.sla_margin_minutes >= 0

    def rank_key(self) -> tuple[bool, bool, int, datetime, str, str]:
        return (
            self.in_preferred_window is not True,
            not self.ends_before_sla,
            self.load_minutes_day,
            self.start_at,
            self.technician_name,
            str(self.technician_id),
        )


def _local_minutes(
    intervals: Iterable[Interval], day: date, zone: ZoneInfo
) -> list[tuple[int, int]]:
    """The parts of UTC `intervals` that fall on local `day`, as wall-clock minutes
    from local midnight (0..1440)."""
    day_start = datetime.combine(day, time(0, 0), tzinfo=zone)
    day_end = datetime.combine(day + timedelta(days=1), time(0, 0), tzinfo=zone)
    out: list[tuple[int, int]] = []
    for start, end in intervals:
        if not (start < day_end and day_start < end):
            continue
        local_start, local_end = start.astimezone(zone), end.astimezone(zone)
        s = 0 if local_start.date() < day else local_start.hour * 60 + local_start.minute
        e = (
            MINUTES_PER_DAY
            if local_end.date() > day
            else local_end.hour * 60 + local_end.minute + (1 if local_end.second else 0)
        )
        out.append((s, e))
    return out


def _instant(day: date, minutes: int, zone: ZoneInfo) -> datetime:
    """Local `day` + `minutes` of wall-clock time, as a UTC instant."""
    local = datetime.combine(day, time(0, 0), tzinfo=zone) + timedelta(minutes=minutes)
    return local.astimezone(UTC)


def _in_window(start: datetime, end: datetime, q: SlotQuery) -> bool | None:
    if q.preferred_start is None and q.preferred_end is None:
        return None
    after_start = q.preferred_start is None or start >= q.preferred_start
    before_end = q.preferred_end is None or end <= q.preferred_end
    return after_start and before_end


def candidate_slots(tech: TechInput, q: SlotQuery) -> list[Suggestion]:
    """Every free slot of one technician in the search range (unranked)."""
    zone = ZoneInfo(q.timezone)
    first_day = q.now.astimezone(zone).date()
    duration = timedelta(minutes=q.duration_minutes)
    out: list[Suggestion] = []
    for offset in range(q.days):
        day = first_day + timedelta(days=offset)
        weekly = sorted((s, e) for wd, s, e in tech.weekly if wd == day.weekday())
        if not weekly:
            continue
        visit_minutes = _local_minutes(tech.visits, day, zone)
        busy = visit_minutes + _local_minutes(tech.time_off, day, zone)
        load = sum(e - s for s, e in visit_minutes)
        available = sum(e - s for s, e in weekly)
        for win_start, win_end in weekly:
            for free_start, free_end in free_slots(win_start, win_end, busy, q.duration_minutes):
                step = q.step_minutes
                m = -(-free_start // step) * step  # first grid point inside the window
                while m + q.duration_minutes <= free_end:
                    start = _instant(day, m, zone)
                    end = start + duration
                    # free_slots() already left the busy time out; the explicit check keeps
                    # the rule visible (half-open: a visit ending at 11:00 allows 11:00).
                    clash = any(overlaps(m, m + q.duration_minutes, s, e) for s, e in busy)
                    if start >= q.now and not clash:
                        margin = (
                            None
                            if q.sla_due_at is None
                            else int((q.sla_due_at - end).total_seconds() // 60)
                        )
                        out.append(
                            Suggestion(
                                technician_id=tech.id,
                                technician_name=tech.name,
                                start_at=start,
                                end_at=end,
                                local_day=day,
                                in_preferred_window=_in_window(start, end, q),
                                sla_margin_minutes=margin,
                                load_minutes_day=load,
                                available_minutes_day=available,
                            )
                        )
                    m += step
    return out


def _with_reasons(picked: list[Suggestion]) -> list[Suggestion]:
    if not picked:
        return []
    least = min(s.load_minutes_day for s in picked)
    earliest = min(s.start_at for s in picked)
    out: list[Suggestion] = []
    for s in picked:
        reasons: list[str] = []
        if s.in_preferred_window is None:
            reasons.append(NO_PREFERRED_WINDOW)
        else:
            reasons.append(
                IN_PREFERRED_WINDOW if s.in_preferred_window else OUTSIDE_PREFERRED_WINDOW
            )
        if s.sla_margin_minutes is None:
            reasons.append(NO_SLA_DUE)
        else:
            reasons.append(BEFORE_SLA_DUE if s.ends_before_sla else AFTER_SLA_DUE)
        if s.load_minutes_day == least:
            reasons.append(LEAST_LOADED)
        if s.start_at == earliest:
            reasons.append(EARLIEST)
        out.append(replace(s, reasons=reasons))
    return out


def suggest(
    techs: Iterable[TechInput],
    q: SlotQuery,
    *,
    limit: int = 3,
    accept: Callable[[Suggestion], bool] = lambda _s: True,
) -> list[Suggestion]:
    """The best `limit` slots, at most one per technician first (see the module docstring).

    `accept` is the final check of one slot (the server's assignment rules); a slot it
    refuses is skipped.
    """
    ranked = sorted(
        (s for tech in techs for s in candidate_slots(tech, q)), key=Suggestion.rank_key
    )
    picked: list[Suggestion] = []
    used: set[uuid.UUID] = set()
    refused: set[int] = set()
    for i, s in enumerate(ranked):
        if len(picked) == limit:
            break
        if s.technician_id in used:
            continue
        if accept(s):
            picked.append(s)
            used.add(s.technician_id)
        else:
            refused.add(i)
    if len(picked) < limit:
        chosen = {(s.technician_id, s.start_at) for s in picked}
        for i, s in enumerate(ranked):
            if len(picked) == limit:
                break
            if i in refused or (s.technician_id, s.start_at) in chosen:
                continue
            if accept(s):
                picked.append(s)
    picked.sort(key=Suggestion.rank_key)
    return _with_reasons(picked)
