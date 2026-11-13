"""Technician utilization (REPORT-03): pure functions, no database.

utilization = scheduled minutes / available minutes, over a period of org-local days.

- Available minutes of one technician: their weekly availability intervals (local wall
  clock of the org timezone) on every day of the period, minus the parts covered by
  their time off. Each interval is converted to UTC separately, so a DST change inside
  the period is counted correctly. Org holidays are NOT subtracted: the scheduler also
  lets a technician work on a holiday when their availability says so.
- Scheduled minutes: the part of each visit [start_at, end_at) inside the period.
- The ratio is NOT capped at 100%. More than 100% means visits stand where the
  technician is no longer available (time off or availability changed after the visit was
  planned); the report flags it as overloaded instead of hiding it.
"""

from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

Interval = tuple[datetime, datetime]


def overlap_seconds(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> int:
    """Length of [a_start, a_end) ∩ [b_start, b_end) in whole seconds (0 if disjoint)."""
    seconds = (min(a_end, b_end) - max(a_start, b_start)).total_seconds()
    return max(0, int(seconds))


def merge(intervals: Iterable[Interval]) -> list[Interval]:
    """Sorted, non-overlapping union of half-open intervals."""
    merged: list[Interval] = []
    for start, end in sorted(i for i in intervals if i[1] > i[0]):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _local_instant(day: date, minutes: int, zone: ZoneInfo) -> datetime:
    """Local wall-clock `minutes` after midnight of `day`, as UTC (1440 = next midnight)."""
    extra_days, rest = divmod(minutes, 24 * 60)
    local = datetime.combine(day + timedelta(days=extra_days), time(rest // 60, rest % 60))
    return local.replace(tzinfo=zone).astimezone(UTC)


def availability_windows(
    weekly: Iterable[tuple[int, int, int]], first_day: date, last_day: date, tz: str
) -> list[Interval]:
    """UTC windows of the weekly intervals (weekday 0 = Monday, start_min, end_min) on
    every local day from `first_day` to `last_day` inclusive."""
    zone = ZoneInfo(tz)
    weekly = list(weekly)
    windows: list[Interval] = []
    day = first_day
    while day <= last_day:
        for weekday, start_min, end_min in weekly:
            if weekday == day.weekday() and end_min > start_min:
                windows.append(
                    (_local_instant(day, start_min, zone), _local_instant(day, end_min, zone))
                )
        day += timedelta(days=1)
    return merge(windows)


def available_minutes(
    weekly: Iterable[tuple[int, int, int]],
    time_off: Iterable[Interval],
    first_day: date,
    last_day: date,
    tz: str,
) -> int:
    """Working minutes of one technician in the period, time off excluded."""
    windows = availability_windows(weekly, first_day, last_day, tz)
    off = merge(time_off)
    seconds = 0
    for start, end in windows:
        seconds += int((end - start).total_seconds())
        seconds -= sum(overlap_seconds(start, end, o_start, o_end) for o_start, o_end in off)
    return seconds // 60


def scheduled_minutes(
    visits: Iterable[Interval], period_start: datetime, period_end: datetime
) -> int:
    """Minutes of the visits inside [period_start, period_end)."""
    seconds = sum(overlap_seconds(s, e, period_start, period_end) for s, e in visits)
    return seconds // 60


def utilization_pct(scheduled: int, available: int) -> float | None:
    """Percent with one decimal, not capped; None when nothing was available."""
    if available <= 0:
        return None
    return round(scheduled * 100 / available, 1)
