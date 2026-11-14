"""SLA working-time math (SLA-01..05). Pure functions: no database, no clock.

Vocabulary:

- *calendar*: weekly working intervals in local wall-clock time of the org timezone, plus
  holiday dates that have no working time at all;
- *events*: what happened to the clock of one request (start, pause, resume, priority
  change, stop, reopen), in order;
- *running segments*: absolute periods `[start, end)` when the clock was running (not
  paused, not stopped); the last one may be open (`end=None`);
- *used time*: working time inside the running segments;
- *budget*: working hours of the current priority (HIGH 8, NORMAL 24, LOW 48);
  remaining = budget - used (a priority change keeps the used time, SLA-05);
- *deadline* (`due_at`): the earliest instant at which used time reaches the budget, if
  the clock keeps running;
- *AT_RISK from* (`at_risk_at`): the earliest instant at which at most 25% of the budget
  of the current priority is left.

Status at `now` (SLA-04, product decision): OVERDUE once `now` is after the deadline,
AT_RISK once `now` reached `at_risk_at`, otherwise ON_TRACK. A stopped clock is judged at
the moment it stopped, so the result is frozen.
"""

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.models.enums import Priority, SlaEventKind, SlaStatus

BUDGETS: Mapping[Priority, timedelta] = {
    Priority.HIGH: timedelta(hours=8),
    Priority.NORMAL: timedelta(hours=24),
    Priority.LOW: timedelta(hours=48),
}

# AT_RISK when the remaining time is at most 1/4 of the budget.
AT_RISK_NUMERATOR = 1
AT_RISK_DENOMINATOR = 4

# How far ahead a deadline is searched. A calendar without any working time would
# otherwise loop forever; such a request simply has no deadline.
MAX_SEARCH_DAYS = 3 * 366

Interval = tuple[time, time]
Segment = tuple[datetime, datetime | None]


def _merge(intervals: Iterable[Interval]) -> tuple[Interval, ...]:
    """Sort and merge overlapping/touching intervals of one weekday."""
    merged: list[Interval] = []
    for start, end in sorted(intervals):
        if end <= start:
            raise ValueError(f"working interval must end after it starts: {start}-{end}")
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return tuple(merged)


@dataclass(frozen=True)
class WorkCalendar:
    """Working time of one organization (ORG-02, SLA-01)."""

    timezone: str
    weekly: Mapping[int, tuple[Interval, ...]]  # weekday (0 = Monday) -> intervals
    holidays: frozenset[date] = frozenset()

    @classmethod
    def build(
        cls,
        timezone: str,
        intervals: Iterable[tuple[int, time, time]],
        holidays: Iterable[date] = (),
    ) -> "WorkCalendar":
        by_day: dict[int, list[Interval]] = {}
        for weekday, start, end in intervals:
            if not 0 <= weekday <= 6:
                raise ValueError(f"weekday must be 0..6, got {weekday}")
            by_day.setdefault(weekday, []).append((start, end))
        ZoneInfo(timezone)  # fail fast on an unknown timezone
        return cls(
            timezone=timezone,
            weekly={day: _merge(rows) for day, rows in by_day.items()},
            holidays=frozenset(holidays),
        )

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


def default_calendar(timezone: str = "Asia/Bishkek") -> WorkCalendar:
    """SLA-01 default: Monday-Friday 09:00-18:00, weekends closed, no holidays."""
    return WorkCalendar.build(timezone, [(day, time(9), time(18)) for day in range(5)])


def _require_aware(value: datetime) -> None:
    if value.tzinfo is None:
        raise ValueError("SLA math needs timezone-aware datetimes")


def working_pieces(
    cal: WorkCalendar, start: datetime, end: datetime | None = None
) -> Iterator[tuple[datetime, datetime]]:
    """Working time inside `[start, end)` as UTC pieces, in order.

    `end=None` means "open": pieces are produced for up to MAX_SEARCH_DAYS days.
    Local times are converted with zoneinfo, so DST zones work too.
    """
    _require_aware(start)
    if end is not None:
        _require_aware(end)
        if end <= start:
            return
    zone = cal.zone
    day = start.astimezone(zone).date()
    last_day = (
        end.astimezone(zone).date() if end is not None else day + timedelta(days=MAX_SEARCH_DAYS)
    )
    while day <= last_day:
        if day not in cal.holidays:
            for local_start, local_end in cal.weekly.get(day.weekday(), ()):
                piece_start = datetime.combine(day, local_start, tzinfo=zone).astimezone(UTC)
                piece_end = datetime.combine(day, local_end, tzinfo=zone).astimezone(UTC)
                piece_start = max(piece_start, start)
                if end is not None:
                    piece_end = min(piece_end, end)
                if piece_start < piece_end:
                    yield piece_start, piece_end
        day += timedelta(days=1)


def working_time(cal: WorkCalendar, start: datetime, end: datetime) -> timedelta:
    """Working time between two instants (zero if `end <= start`)."""
    total = timedelta(0)
    for piece_start, piece_end in working_pieces(cal, start, end):
        total += piece_end - piece_start
    return total


def instant_before(cal: WorkCalendar, end: datetime, amount: timedelta) -> datetime | None:
    """Latest instant `t <= end` with `working_time(cal, t, end) == amount`.

    The inverse of counting forward: "when did a clock start that has used exactly
    `amount` of working time by `end`?" (the demo seed uses it to create requests that
    are AT_RISK or OVERDUE on any day it runs). None if the calendar has too little
    working time within MAX_SEARCH_DAYS before `end`.
    """
    _require_aware(end)
    if amount <= timedelta(0):
        return end
    zone = cal.zone
    left = amount
    day = end.astimezone(zone).date()
    for _ in range(MAX_SEARCH_DAYS + 1):
        day_start = datetime.combine(day, time(0), tzinfo=zone).astimezone(UTC)
        pieces = list(working_pieces(cal, day_start, min(end, day_start + timedelta(days=1))))
        for piece_start, piece_end in reversed(pieces):
            length = piece_end - piece_start
            if length >= left:
                return piece_end - left
            left -= length
        day -= timedelta(days=1)
    return None


# How many working intervals `next_working_start` looks at before it gives up on finding
# one long enough for the whole visit (about four months of Mon-Fri days).
NEXT_START_MAX_PIECES = 90


def next_working_start(
    cal: WorkCalendar, now: datetime, duration: timedelta, step_minutes: int = 30
) -> datetime | None:
    """Default start of a new visit (SCHED-03 UX): the first instant `>= now` that lies in
    working time of the org calendar (weekends and holidays skipped), is a multiple of
    `step_minutes` in local wall-clock time and leaves room for the whole `duration` inside
    the same working interval. If no interval is long enough, the first aligned working
    instant is returned. None only for a calendar without working time.
    """
    _require_aware(now)
    if step_minutes <= 0 or 1440 % step_minutes:
        raise ValueError("step_minutes must divide a day")
    zone = cal.zone
    fallback: datetime | None = None
    for index, (piece_start, piece_end) in enumerate(working_pieces(cal, now)):
        if index >= NEXT_START_MAX_PIECES:
            break
        local = piece_start.astimezone(zone)
        minutes = local.hour * 60 + local.minute + (1 if local.second or local.microsecond else 0)
        aligned = -(-minutes // step_minutes) * step_minutes
        if aligned >= 1440:
            continue
        candidate = datetime.combine(
            local.date(), time(aligned // 60, aligned % 60), tzinfo=zone
        ).astimezone(UTC)
        if candidate >= piece_end:
            continue
        if candidate + duration <= piece_end:
            return candidate
        if fallback is None:
            fallback = candidate
    return fallback


# --- events -----------------------------------------------------------------------------


@dataclass(frozen=True)
class SlaEvent:
    kind: SlaEventKind
    at: datetime
    priority: Priority | None = None  # STARTED and PRIORITY_CHANGED only


@dataclass(frozen=True)
class Replay:
    """The clock after applying all events."""

    started_at: datetime
    priority: Priority
    segments: tuple[Segment, ...]
    paused_since: datetime | None
    stopped_at: datetime | None


def replay(events: Sequence[SlaEvent]) -> Replay:
    """Turn ordered events into running segments.

    The clock runs while it is neither paused nor stopped. Repeated events that do not
    change anything (PAUSED while paused, STOPPED while stopped, ...) are ignored, so a
    repeated stop never moves the frozen moment.
    """
    first = events[0] if events else None
    if first is None or first.kind is not SlaEventKind.STARTED or first.priority is None:
        raise ValueError("the first SLA event must be STARTED with a priority")
    for event in events:
        _require_aware(event.at)
    priority: Priority = first.priority
    paused = stopped = False
    paused_since: datetime | None = None
    stopped_at: datetime | None = None
    segments: list[Segment] = []
    running_since: datetime | None = first.at

    for event in events[1:]:
        if event.at < first.at:
            raise ValueError("an SLA event cannot happen before the start")
        was_running = not paused and not stopped
        kind = event.kind
        if kind is SlaEventKind.STARTED:
            raise ValueError("an SLA clock starts only once")
        if kind is SlaEventKind.PAUSED and not paused:
            paused, paused_since = True, event.at
        elif kind is SlaEventKind.RESUMED and paused:
            paused, paused_since = False, None
        elif kind is SlaEventKind.STOPPED and not stopped:
            stopped, stopped_at = True, event.at
        elif kind is SlaEventKind.REOPENED and stopped:
            stopped, stopped_at = False, None
        elif kind is SlaEventKind.PRIORITY_CHANGED:
            if event.priority is None:
                raise ValueError("PRIORITY_CHANGED needs the new priority")
            priority = event.priority
        is_running = not paused and not stopped
        if was_running and not is_running:
            assert running_since is not None  # noqa: S101 - set whenever the clock runs
            segments.append((running_since, event.at))
            running_since = None
        elif not was_running and is_running:
            running_since = event.at

    if running_since is not None:
        segments.append((running_since, None))
    return Replay(
        started_at=first.at,
        priority=priority,
        segments=tuple(segments),
        paused_since=paused_since,
        stopped_at=stopped_at,
    )


def used_time(cal: WorkCalendar, segments: Sequence[Segment], until: datetime) -> timedelta:
    """Working time inside the running segments, up to `until`."""
    total = timedelta(0)
    for start, end in segments:
        stop = until if end is None else min(end, until)
        total += working_time(cal, start, stop)
    return total


def instant_of_used(
    cal: WorkCalendar, segments: Sequence[Segment], target: timedelta
) -> datetime | None:
    """Earliest instant at which the used time reaches `target`.

    None if it is never reached: the clock is paused/stopped before that, or the calendar
    has no working time within MAX_SEARCH_DAYS.
    """
    if not segments:
        return None
    if target <= timedelta(0):
        return segments[0][0]
    used = timedelta(0)
    for start, end in segments:
        for piece_start, piece_end in working_pieces(cal, start, end):
            length = piece_end - piece_start
            if used + length >= target:
                return piece_start + (target - used)
            used += length
    return None


def status_at(now: datetime, due_at: datetime | None, at_risk_at: datetime | None) -> SlaStatus:
    """SLA-04 status at `now`; the same rule is used in SQL (`services/sla.py`)."""
    if due_at is not None and now > due_at:
        return SlaStatus.OVERDUE
    if at_risk_at is not None and now >= at_risk_at:
        return SlaStatus.AT_RISK
    return SlaStatus.ON_TRACK


def at_risk_target(budget: timedelta) -> timedelta:
    """Used time after which at most 25% of `budget` is left."""
    return budget - budget * AT_RISK_NUMERATOR / AT_RISK_DENOMINATOR


@dataclass(frozen=True)
class SlaState:
    priority: Priority
    budget: timedelta
    used: timedelta
    remaining: timedelta  # negative when overdue
    due_at: datetime | None  # None while paused (deadline not known yet)
    at_risk_at: datetime | None
    paused_since: datetime | None
    stopped_at: datetime | None
    status: SlaStatus


def evaluate(cal: WorkCalendar, events: Sequence[SlaEvent], now: datetime) -> SlaState:
    """Full SLA state of one request at `now` (stopped clocks are judged at the stop)."""
    _require_aware(now)
    r = replay(events)
    budget = BUDGETS[r.priority]
    judged_at = r.stopped_at if r.stopped_at is not None else now
    used = used_time(cal, r.segments, judged_at)

    # Deadline as if the clock kept running. A clock stopped while running keeps the
    # deadline it had at that moment; a paused clock has no deadline yet (unless it was
    # already passed before the pause).
    projection = list(r.segments)
    if r.stopped_at is not None and r.paused_since is None:
        projection.append((r.stopped_at, None))
    due_at = instant_of_used(cal, projection, budget)
    at_risk_at = instant_of_used(cal, projection, at_risk_target(budget))
    return SlaState(
        priority=r.priority,
        budget=budget,
        used=used,
        remaining=budget - used,
        due_at=due_at,
        at_risk_at=at_risk_at,
        paused_since=r.paused_since,
        stopped_at=r.stopped_at,
        status=status_at(judged_at, due_at, at_risk_at),
    )
