"""SLA working-time math (SLA-01..05, E2E-07), pure functions, no database.

Part 1 are the examples the project owner computed by hand in `_private/sla_examples.md`;
their expected values are copied unchanged. Part 2 are extra cases added by the AI
assistant (marked as such).

Calendar: Asia/Bishkek (UTC+6), Monday-Friday 09:00-18:00. Fri 2026-11-13 ... Mon 2026-11-23.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.domain.sla import (
    SlaEvent,
    WorkCalendar,
    default_calendar,
    evaluate,
    instant_before,
    instant_of_used,
    next_working_start,
    replay,
    working_time,
)
from app.models.enums import Priority, SlaEventKind, SlaStatus

BISHKEK = ZoneInfo("Asia/Bishkek")
CAL = default_calendar()
K = SlaEventKind


def bishkek(day: int, hhmm: str, month: int = 11) -> datetime:
    """Local time in Bishkek on 2026-<month>-<day>, as an aware datetime."""
    return datetime.combine(date(2026, month, day), time.fromisoformat(hhmm), tzinfo=BISHKEK)


def started(day: int, hhmm: str, priority: Priority) -> SlaEvent:
    return SlaEvent(K.STARTED, bishkek(day, hhmm), priority)


def due(cal: WorkCalendar, *events: SlaEvent) -> datetime | None:
    return evaluate(cal, list(events), events[0].at).due_at


# --- Part 1: the owner's examples (expected values must not be changed) -----------------


def test_example_1_high_friday_afternoon_crosses_the_weekend() -> None:
    # HIGH, created Fri 13.11 16:00 -> Mon 16.11 15:00
    assert due(CAL, started(13, "16:00", Priority.HIGH)) == bishkek(16, "15:00")


def test_example_2_normal_wednesday_morning() -> None:
    # NORMAL, created Wed 11.11 10:00 -> Fri 13.11 16:00
    assert due(CAL, started(11, "10:00", Priority.NORMAL)) == bishkek(13, "16:00")


def test_example_3_low_created_on_saturday() -> None:
    # LOW, created Sat 14.11 12:00 (day off) -> Mon 23.11 12:00
    assert due(CAL, started(14, "12:00", Priority.LOW)) == bishkek(23, "12:00")


def test_example_4_monday_is_a_holiday() -> None:
    # HIGH, created Fri 13.11 16:00, Mon 16.11 is a holiday -> Tue 17.11 15:00
    cal = WorkCalendar.build(
        "Asia/Bishkek", [(d, time(9), time(18)) for d in range(5)], [date(2026, 11, 16)]
    )
    assert due(cal, started(13, "16:00", Priority.HIGH)) == bishkek(17, "15:00")


def test_example_5_estimate_pause() -> None:
    # HIGH, created Mon 16.11 10:00; estimate waited for approval 11:00-14:00 -> Tue 17.11 12:00
    events = [
        started(16, "10:00", Priority.HIGH),
        SlaEvent(K.PAUSED, bishkek(16, "11:00")),
        SlaEvent(K.RESUMED, bishkek(16, "14:00")),
    ]
    state = evaluate(CAL, events, bishkek(16, "14:00"))
    assert state.due_at == bishkek(17, "12:00")


def test_example_6_priority_change_keeps_used_time() -> None:
    # NORMAL, created Mon 16.11 09:00; at 13:00 changed to HIGH -> Mon 16.11 17:00
    events = [
        started(16, "09:00", Priority.NORMAL),
        SlaEvent(K.PRIORITY_CHANGED, bishkek(16, "13:00"), Priority.HIGH),
    ]
    state = evaluate(CAL, events, bishkek(16, "13:00"))
    assert state.due_at == bishkek(16, "17:00")
    assert state.used == timedelta(hours=4)
    assert state.remaining == timedelta(hours=4)


def test_example_7_at_risk_and_overdue_moments_of_example_1() -> None:
    # AT_RISK from Mon 16.11 13:00, OVERDUE after Mon 16.11 15:00
    events = [started(13, "16:00", Priority.HIGH)]
    state = evaluate(CAL, events, bishkek(13, "16:00"))
    assert state.at_risk_at == bishkek(16, "13:00")
    assert state.due_at == bishkek(16, "15:00")

    def status(at: datetime) -> SlaStatus:
        return evaluate(CAL, events, at).status

    assert status(bishkek(16, "12:59")) is SlaStatus.ON_TRACK
    assert status(bishkek(16, "13:00")) is SlaStatus.AT_RISK
    assert status(bishkek(16, "15:00")) is SlaStatus.AT_RISK
    assert status(bishkek(16, "15:00") + timedelta(seconds=1)) is SlaStatus.OVERDUE


# --- Part 2: extra cases added by the AI assistant ---------------------------------------


def test_created_one_minute_before_closing() -> None:
    # HIGH, Fri 13.11 17:59: 1 minute on Friday, 7 h 59 min on Monday -> Mon 16:59.
    assert due(CAL, started(13, "17:59", Priority.HIGH)) == bishkek(16, "16:59")


def test_created_at_night_starts_counting_at_opening() -> None:
    # HIGH, Tue 17.11 03:00 -> the clock starts at 09:00 -> Tue 17:00.
    assert due(CAL, started(17, "03:00", Priority.HIGH)) == bishkek(17, "17:00")


def test_estimate_waiting_over_the_weekend() -> None:
    # HIGH, Fri 13.11 10:00: 2 h used until the pause at 12:00, estimate approved
    # Mon 16.11 11:00 -> 6 h left from 11:00 -> Mon 17:00 (nothing lost or gained at the weekend).
    events = [
        started(13, "10:00", Priority.HIGH),
        SlaEvent(K.PAUSED, bishkek(13, "12:00")),
        SlaEvent(K.RESUMED, bishkek(16, "11:00")),
    ]
    assert evaluate(CAL, events, bishkek(16, "11:00")).due_at == bishkek(16, "17:00")


def test_paused_clock_has_no_deadline_and_does_not_use_time() -> None:
    events = [
        started(16, "09:00", Priority.HIGH),
        SlaEvent(K.PAUSED, bishkek(16, "10:00")),
    ]
    state = evaluate(CAL, events, bishkek(20, "17:00"))
    assert state.due_at is None
    assert state.used == timedelta(hours=1)
    assert state.paused_since == bishkek(16, "10:00")
    assert state.status is SlaStatus.ON_TRACK


def test_deadline_at_the_end_of_a_day_is_overdue_on_the_weekend() -> None:
    # Product decision: OVERDUE as soon as the deadline has passed. HIGH Fri 13.11 10:00
    # -> deadline Fri 18:00; on Saturday no working time passed, but it is overdue.
    events = [started(13, "10:00", Priority.HIGH)]
    state = evaluate(CAL, events, bishkek(14, "10:00"))
    assert state.due_at == bishkek(13, "18:00")
    assert state.remaining == timedelta(0)
    assert state.status is SlaStatus.OVERDUE


def test_priority_change_to_an_exhausted_budget_is_overdue_at_once() -> None:
    # LOW for 10 working hours, then HIGH (8 h): overdue since 8 h were used.
    events = [
        started(16, "09:00", Priority.LOW),
        SlaEvent(K.PRIORITY_CHANGED, bishkek(17, "10:00"), Priority.HIGH),
    ]
    state = evaluate(CAL, events, bishkek(17, "10:00"))
    assert state.used == timedelta(hours=10)
    assert state.remaining == timedelta(hours=-2)
    assert state.due_at == bishkek(16, "17:00")
    assert state.status is SlaStatus.OVERDUE


def test_at_risk_threshold_uses_the_budget_of_the_current_priority() -> None:
    # Product decision for example 6: 25% of the HIGH budget (2 h) -> AT_RISK from 15:00.
    events = [
        started(16, "09:00", Priority.NORMAL),
        SlaEvent(K.PRIORITY_CHANGED, bishkek(16, "13:00"), Priority.HIGH),
    ]
    assert evaluate(CAL, events, bishkek(16, "13:00")).at_risk_at == bishkek(16, "15:00")
    assert evaluate(CAL, events, bishkek(16, "14:59")).status is SlaStatus.ON_TRACK
    assert evaluate(CAL, events, bishkek(16, "15:00")).status is SlaStatus.AT_RISK


def test_stopped_result_is_frozen() -> None:
    # Completed 1 h before the deadline (AT_RISK at that moment) and still so a month later.
    events = [
        started(16, "09:00", Priority.HIGH),
        SlaEvent(K.STOPPED, bishkek(16, "16:00")),
    ]
    later = evaluate(CAL, events, bishkek(20, "12:00", month=12))
    assert later.stopped_at == bishkek(16, "16:00")
    assert later.status is SlaStatus.AT_RISK  # 1 h left <= 2 h
    assert later.remaining == timedelta(hours=1)
    assert later.due_at == bishkek(16, "17:00")


def test_completed_late_stays_overdue() -> None:
    events = [
        started(16, "09:00", Priority.HIGH),
        SlaEvent(K.STOPPED, bishkek(17, "10:00")),
    ]
    state = evaluate(CAL, events, bishkek(30, "10:00"))
    # Mon 09-18 (9 h) + Tue 09-10 (1 h) = 10 h used of 8 h.
    assert state.status is SlaStatus.OVERDUE
    assert state.remaining == timedelta(hours=-2)
    assert state.due_at == bishkek(16, "17:00")


def test_reopened_continues_without_counting_the_stopped_time() -> None:
    # HIGH Mon 09:00, completed 12:00 (3 h used), reopened Tue 09:00 -> 5 h left -> Tue 14:00.
    events = [
        started(16, "09:00", Priority.HIGH),
        SlaEvent(K.STOPPED, bishkek(16, "12:00")),
        SlaEvent(K.REOPENED, bishkek(17, "09:00")),
    ]
    state = evaluate(CAL, events, bishkek(17, "09:00"))
    assert state.stopped_at is None
    assert state.due_at == bishkek(17, "14:00")


def test_repeated_events_are_ignored() -> None:
    events = [
        started(16, "09:00", Priority.HIGH),
        SlaEvent(K.STOPPED, bishkek(16, "10:00")),
        SlaEvent(K.STOPPED, bishkek(16, "15:00")),  # must not move the frozen moment
        SlaEvent(K.RESUMED, bishkek(16, "16:00")),  # was not paused: no effect
    ]
    assert replay(events).stopped_at == bishkek(16, "10:00")


def test_holiday_and_pause_together() -> None:
    # E2E-07: HIGH Fri 13.11 16:00 (2 h), paused Fri 17:00-Tue 10:00, Mon is a holiday.
    # Used 1 h before the pause, 7 h left from Tue 10:00 -> Tue 17:00.
    cal = WorkCalendar.build(
        "Asia/Bishkek", [(d, time(9), time(18)) for d in range(5)], [date(2026, 11, 16)]
    )
    events = [
        started(13, "16:00", Priority.HIGH),
        SlaEvent(K.PAUSED, bishkek(13, "17:00")),
        SlaEvent(K.RESUMED, bishkek(17, "10:00")),
    ]
    assert evaluate(cal, events, bishkek(17, "10:00")).due_at == bishkek(17, "17:00")


def test_several_intervals_per_day_lunch_break() -> None:
    cal = WorkCalendar.build(
        "Asia/Bishkek",
        [(d, time(9), time(13)) for d in range(5)] + [(d, time(14), time(18)) for d in range(5)],
    )
    # HIGH Mon 09:00: 4 h before lunch, 4 h after -> Mon 18:00.
    assert due(cal, started(16, "09:00", Priority.HIGH)) == bishkek(16, "18:00")
    assert working_time(cal, bishkek(16, "12:00"), bishkek(16, "15:00")) == timedelta(hours=2)


def test_overlapping_intervals_are_not_counted_twice() -> None:
    cal = WorkCalendar.build("Asia/Bishkek", [(0, time(9), time(12)), (0, time(11), time(13))])
    assert working_time(cal, bishkek(16, "00:00"), bishkek(17, "00:00")) == timedelta(hours=4)


def test_calendar_without_working_time_has_no_deadline() -> None:
    cal = WorkCalendar.build("Asia/Bishkek", [])
    state = evaluate(cal, [started(16, "09:00", Priority.HIGH)], bishkek(30, "09:00"))
    assert state.due_at is None
    assert state.status is SlaStatus.ON_TRACK


def test_daylight_saving_timezone_counts_real_hours() -> None:
    # Europe/Berlin switches to winter time on 2026-10-25 (Sunday): no effect on a
    # Mon-Fri calendar, but local intervals are converted per day. HIGH Fri 23.10 14:00
    # (CEST, UTC+2) -> 4 h Friday, 4 h Monday 26.10 (CET, UTC+1) -> Mon 13:00 local.
    berlin = ZoneInfo("Europe/Berlin")
    cal = default_calendar("Europe/Berlin")
    start = datetime(2026, 10, 23, 14, 0, tzinfo=berlin)
    got = due(cal, SlaEvent(K.STARTED, start, Priority.HIGH))
    assert got == datetime(2026, 10, 26, 13, 0, tzinfo=berlin)
    assert got is not None and got.astimezone(UTC).hour == 12


def test_naive_datetimes_are_refused() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        working_time(CAL, datetime(2026, 11, 16, 9), datetime(2026, 11, 16, 10))


def test_first_event_must_be_started() -> None:
    with pytest.raises(ValueError, match="STARTED"):
        replay([SlaEvent(K.PAUSED, bishkek(16, "09:00"))])


def test_instant_of_used_returns_exact_end_of_piece() -> None:
    segments = [(bishkek(16, "09:00"), None)]
    assert instant_of_used(CAL, segments, timedelta(hours=9)) == bishkek(16, "18:00")
    assert instant_of_used(CAL, segments, timedelta(hours=9, seconds=1)) == bishkek(
        17, "09:00"
    ) + timedelta(seconds=1)


# --- instant_before: counting working time backwards (added in phase 7 for the seed) ------


def test_instant_before_inside_one_working_day() -> None:
    # Wed 18.11 15:00 minus 2 working hours -> Wed 13:00
    assert instant_before(CAL, bishkek(18, "15:00"), timedelta(hours=2)) == bishkek(18, "13:00")


def test_instant_before_skips_the_night_and_the_weekend() -> None:
    # Mon 16.11 10:00 minus 3 working hours: 1 h on Monday, 2 h on Friday 13.11 -> Fri 16:00
    assert instant_before(CAL, bishkek(16, "10:00"), timedelta(hours=3)) == bishkek(13, "16:00")


def test_instant_before_from_a_saturday_and_over_a_holiday() -> None:
    cal = WorkCalendar.build(
        "Asia/Bishkek", [(d, time(9), time(18)) for d in range(5)], [date(2026, 11, 20)]
    )
    # Sat 21.11 12:00 minus 4 h: Friday 20.11 is a holiday -> Thu 19.11 14:00
    assert instant_before(cal, bishkek(21, "12:00"), timedelta(hours=4)) == bishkek(19, "14:00")


@pytest.mark.parametrize("hours", [1, 7, 9, 23, 30])
def test_instant_before_is_the_inverse_of_working_time(hours: int) -> None:
    end = bishkek(18, "11:30")
    start = instant_before(CAL, end, timedelta(hours=hours))
    assert start is not None
    assert working_time(CAL, start, end) == timedelta(hours=hours)


def test_instant_before_without_working_time_is_none() -> None:
    closed = WorkCalendar.build("Asia/Bishkek", [])
    assert instant_before(closed, bishkek(18, "11:30"), timedelta(hours=1)) is None


# --- next_working_start: default start of a new visit (AI assistant) ----------------------

HOUR = timedelta(hours=1)


@pytest.mark.parametrize(
    ("now", "duration", "expected"),
    [
        # Saturday 14.11 13:00 -> Monday 16.11 09:00 (the manual-check bug: "now" on a weekend)
        (bishkek(14, "13:00"), HOUR, bishkek(16, "09:00")),
        # Friday 17:50: nothing fits any more -> Monday 09:00
        (bishkek(13, "17:50"), HOUR, bishkek(16, "09:00")),
        # Tuesday 10:10 -> rounded up to the 30-minute grid
        (bishkek(17, "10:10"), HOUR, bishkek(17, "10:30")),
        # exactly on the grid stays as is
        (bishkek(17, "11:00"), HOUR, bishkek(17, "11:00")),
        # a 1-hour visit does not start at 17:30 -> next working day 09:00
        (bishkek(17, "17:20"), HOUR, bishkek(18, "09:00")),
        # but a 30-minute one does
        (bishkek(17, "17:20"), timedelta(minutes=30), bishkek(17, "17:30")),
        # before opening time -> 09:00 the same day
        (bishkek(18, "06:15"), HOUR, bishkek(18, "09:00")),
    ],
)
def test_next_working_start(now: datetime, duration: timedelta, expected: datetime) -> None:
    assert next_working_start(CAL, now, duration) == expected


def test_next_working_start_skips_holidays() -> None:
    cal = WorkCalendar.build(
        "Asia/Bishkek", [(d, time(9), time(18)) for d in range(5)], [date(2026, 11, 20)]
    )
    # Thursday 19.11 after hours; Friday 20.11 is a holiday -> Monday 23.11 09:00
    assert next_working_start(cal, bishkek(19, "18:30"), HOUR) == bishkek(23, "09:00")


def test_next_working_start_falls_back_when_the_visit_is_longer_than_a_day() -> None:
    # 12 hours never fit into 09-18: the first aligned working instant is returned
    assert next_working_start(CAL, bishkek(17, "10:10"), timedelta(hours=12)) == bishkek(
        17, "10:30"
    )


def test_next_working_start_without_working_time_is_none() -> None:
    closed = WorkCalendar.build("Asia/Bishkek", [])
    assert next_working_start(closed, bishkek(17, "10:00"), HOUR) is None


def test_next_working_start_needs_an_aware_now() -> None:
    with pytest.raises(ValueError):
        next_working_start(CAL, datetime(2026, 11, 17, 10), HOUR)
