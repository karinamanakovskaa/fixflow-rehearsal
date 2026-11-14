"""Pure utilization math (REPORT-03): exact minutes, time off, DST, no cap."""

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from app.domain import utilization as u

BISHKEK = ZoneInfo("Asia/Bishkek")
OFFICE = [(d, 9 * 60, 18 * 60) for d in range(5)]  # Mon-Fri 09:00-18:00
MONDAY = date(2026, 11, 16)
SUNDAY = date(2026, 11, 22)


def local(day: date, hhmm: str, zone: ZoneInfo = BISHKEK) -> datetime:
    return datetime.combine(day, time.fromisoformat(hhmm), tzinfo=zone).astimezone(UTC)


def test_one_office_week_is_2700_minutes() -> None:
    assert u.available_minutes(OFFICE, [], MONDAY, SUNDAY, "Asia/Bishkek") == 5 * 9 * 60


def test_weekend_days_and_other_weekdays_count_nothing() -> None:
    saturday = date(2026, 11, 21)
    assert u.available_minutes(OFFICE, [], saturday, SUNDAY, "Asia/Bishkek") == 0
    assert u.available_minutes(OFFICE, [], MONDAY, MONDAY, "Asia/Bishkek") == 540


def test_time_off_is_subtracted_once_even_when_it_overlaps_itself() -> None:
    tuesday = date(2026, 11, 17)
    off = [
        (local(tuesday, "12:00"), local(tuesday, "14:00")),
        (local(tuesday, "13:00"), local(tuesday, "15:00")),  # overlaps the first one
        (local(tuesday, "20:00"), local(tuesday, "22:00")),  # outside working hours
    ]
    assert u.available_minutes(OFFICE, off, MONDAY, SUNDAY, "Asia/Bishkek") == 2700 - 180


def test_whole_day_time_off_removes_the_day() -> None:
    wednesday = date(2026, 11, 18)
    off = [(local(wednesday, "00:00"), local(date(2026, 11, 19), "00:00"))]
    assert u.available_minutes(OFFICE, off, MONDAY, SUNDAY, "Asia/Bishkek") == 2700 - 540


def test_dst_day_has_23_hours() -> None:
    # 2026-03-29 (Sunday): Europe/Berlin moves clocks from 02:00 to 03:00.
    all_sunday = [(6, 0, 24 * 60)]
    dst_day = date(2026, 3, 29)
    assert u.available_minutes(all_sunday, [], dst_day, dst_day, "Europe/Berlin") == 23 * 60
    normal_sunday = date(2026, 3, 22)
    assert (
        u.available_minutes(all_sunday, [], normal_sunday, normal_sunday, "Europe/Berlin")
        == 24 * 60
    )


def test_scheduled_minutes_are_clipped_to_the_period() -> None:
    start, end = local(MONDAY, "00:00"), local(date(2026, 11, 17), "00:00")
    visits = [
        (local(MONDAY, "10:00"), local(MONDAY, "11:30")),  # 90 inside
        (local(date(2026, 11, 15), "23:00"), local(MONDAY, "01:00")),  # 60 inside
        (local(date(2026, 11, 17), "10:00"), local(date(2026, 11, 17), "11:00")),  # outside
    ]
    assert u.scheduled_minutes(visits, start, end) == 150


def test_percentage_has_one_decimal_and_no_cap() -> None:
    assert u.utilization_pct(600, 2700) == 22.2
    assert u.utilization_pct(2700, 2700) == 100.0
    assert u.utilization_pct(3000, 2700) == 111.1
    assert u.utilization_pct(0, 2700) == 0.0
    assert u.utilization_pct(60, 0) is None


def test_merge_joins_touching_and_overlapping_intervals() -> None:
    a, b, c = local(MONDAY, "09:00"), local(MONDAY, "10:00"), local(MONDAY, "11:00")
    assert u.merge([(b, c), (a, b)]) == [(a, c)]
    assert u.merge([(a, b), (c, c)]) == [(a, b)]  # empty interval dropped
