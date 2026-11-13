"""Pure helpers for technician availability (SCHED-01/02, SCHED-07).

Weekly availability is stored as local wall-clock intervals (minutes or `time`) in the
organization's IANA timezone; visits are stored as UTC instants. These functions convert
between the two. Interval checks use `domain/slots.py` (half-open [start, end)).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.domain.slots import overlaps

MINUTES_PER_DAY = 24 * 60


def minutes_of(t: time) -> int:
    """09:30 -> 570."""
    return t.hour * 60 + t.minute


@dataclass(frozen=True)
class LocalWindow:
    """A visit expressed in local time: one calendar day, minutes from local midnight."""

    day: date
    weekday: int  # 0 = Monday
    start_min: int
    end_min: int  # up to 1440 (a visit may end exactly at local midnight)


def local_window(start_at: datetime, end_at: datetime, tz: str) -> LocalWindow | None:
    """The visit [start_at, end_at) in local time of `tz`, or None if it spans more than
    one local day (it cannot fit into a weekly availability interval then)."""
    zone = ZoneInfo(tz)
    local_start = start_at.astimezone(zone)
    local_end = end_at.astimezone(zone)
    day = local_start.date()
    start_min = local_start.hour * 60 + local_start.minute
    if local_end.date() == day:
        end_min = local_end.hour * 60 + local_end.minute
    elif local_end.date() == day + timedelta(days=1) and local_end.time() == time(0, 0):
        end_min = MINUTES_PER_DAY
    else:
        return None
    return LocalWindow(day=day, weekday=day.weekday(), start_min=start_min, end_min=end_min)


def fits_availability(window: LocalWindow, intervals: Iterable[tuple[int, int, int]]) -> bool:
    """True if the whole visit lies inside ONE availability interval of its weekday.

    `intervals` are (weekday, start_min, end_min) tuples.
    """
    return any(
        weekday == window.weekday and start <= window.start_min and window.end_min <= end
        for weekday, start, end in intervals
    )


def overlaps_any(start: int, end: int, intervals: Iterable[tuple[int, int]]) -> bool:
    """True if [start, end) overlaps at least one of `intervals` (minutes)."""
    return any(overlaps(start, end, s, e) for s, e in intervals)


def local_day_bounds_utc(first_day: date, days: int, tz: str) -> tuple[datetime, datetime]:
    """UTC instants of local midnight of `first_day` and of the day after the last day.

    Correct across DST changes because each midnight is localized separately.
    """
    zone = ZoneInfo(tz)
    start = datetime.combine(first_day, time(0, 0), tzinfo=zone)
    end = datetime.combine(first_day + timedelta(days=days), time(0, 0), tzinfo=zone)
    return start.astimezone(UTC), end.astimezone(UTC)


def week_start(day: date) -> date:
    """Monday of the week that contains `day`."""
    return day - timedelta(days=day.weekday())
