"""Pure availability helpers: local time of the org vs UTC instants (SCHED-01/02)."""

from datetime import UTC, date, datetime

from app.domain.availability import (
    LocalWindow,
    fits_availability,
    local_day_bounds_utc,
    local_window,
    overlaps_any,
    week_start,
)

BISHKEK = "Asia/Bishkek"  # UTC+6, no DST
MON_9_18 = [(0, 540, 1080)]


def test_local_window_converts_utc_to_bishkek() -> None:
    # 2026-11-16 is a Monday. 05:00 UTC = 11:00 in Bishkek.
    w = local_window(
        datetime(2026, 11, 16, 5, tzinfo=UTC), datetime(2026, 11, 16, 6, tzinfo=UTC), BISHKEK
    )
    assert w == LocalWindow(day=date(2026, 11, 16), weekday=0, start_min=660, end_min=720)


def test_utc_date_differs_from_local_date() -> None:
    # 20:00 UTC on Sunday is 02:00 on Monday in Bishkek.
    w = local_window(
        datetime(2026, 11, 15, 20, tzinfo=UTC), datetime(2026, 11, 15, 21, tzinfo=UTC), BISHKEK
    )
    assert w is not None and (w.day, w.weekday, w.start_min) == (date(2026, 11, 16), 0, 120)


def test_visit_crossing_local_midnight_has_no_window() -> None:
    # 23:30-00:30 local
    w = local_window(
        datetime(2026, 11, 16, 17, 30, tzinfo=UTC),
        datetime(2026, 11, 16, 18, 30, tzinfo=UTC),
        BISHKEK,
    )
    assert w is None


def test_visit_ending_exactly_at_local_midnight_is_one_day() -> None:
    w = local_window(
        datetime(2026, 11, 16, 17, tzinfo=UTC), datetime(2026, 11, 16, 18, tzinfo=UTC), BISHKEK
    )
    assert w is not None and (w.start_min, w.end_min) == (1380, 1440)


def test_fits_availability_needs_the_whole_visit_inside_one_interval() -> None:
    def window(start: int, end: int, weekday: int = 0) -> LocalWindow:
        return LocalWindow(day=date(2026, 11, 16), weekday=weekday, start_min=start, end_min=end)

    assert fits_availability(window(540, 600), MON_9_18)  # 09:00-10:00
    assert fits_availability(window(1020, 1080), MON_9_18)  # 17:00-18:00 ends at the edge
    assert not fits_availability(window(1050, 1110), MON_9_18)  # 17:30-18:30
    assert not fits_availability(window(500, 560), MON_9_18)  # starts before 09:00
    assert not fits_availability(window(540, 600, weekday=1), MON_9_18)  # Tuesday
    # Two intervals with a lunch break: a visit across the break does not fit.
    split = [(0, 540, 780), (0, 840, 1080)]
    assert fits_availability(window(600, 780), split)
    assert not fits_availability(window(750, 870), split)


def test_overlaps_any_is_half_open() -> None:
    assert overlaps_any(660, 720, [(600, 660), (720, 780)]) is False
    assert overlaps_any(660, 721, [(720, 780)]) is True


def test_local_day_and_week_bounds() -> None:
    start, end = local_day_bounds_utc(date(2026, 11, 16), 1, BISHKEK)
    assert start == datetime(2026, 11, 15, 18, tzinfo=UTC)
    assert end == datetime(2026, 11, 16, 18, tzinfo=UTC)
    assert week_start(date(2026, 11, 19)) == date(2026, 11, 16)
    _, week_end = local_day_bounds_utc(date(2026, 11, 16), 7, BISHKEK)
    assert week_end == datetime(2026, 11, 22, 18, tzinfo=UTC)
