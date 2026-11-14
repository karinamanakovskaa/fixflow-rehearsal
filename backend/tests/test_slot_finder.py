"""Smart Slot Finder, pure part (`domain/slot_finder.py`). No database.

The world: Asia/Bishkek (UTC+6, no DST). `now` is Monday 2030-01-07 08:00 local.
Technicians work Monday-Friday 09:00-18:00 local; visits last 60 minutes.
"""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.domain import slot_finder as sf

TZ = "Asia/Bishkek"
ZONE = ZoneInfo(TZ)
MONDAY = date(2030, 1, 7)
WEEKDAYS = [(d, 9 * 60, 18 * 60) for d in range(5)]


def at(hhmm: str, day: int = 0) -> datetime:
    """Local `hhmm` on MONDAY + `day`, as a UTC instant."""
    local = datetime.combine(MONDAY + timedelta(days=day), time.fromisoformat(hhmm), tzinfo=ZONE)
    return local.astimezone(UTC)


def tech(
    name: str,
    *,
    weekly: list[tuple[int, int, int]] | None = None,
    time_off: list[tuple[datetime, datetime]] | None = None,
    visits: list[tuple[datetime, datetime]] | None = None,
) -> sf.TechInput:
    return sf.TechInput(
        id=uuid.uuid4(),
        name=name,
        weekly=WEEKDAYS if weekly is None else weekly,
        time_off=time_off or [],
        visits=visits or [],
    )


def query(
    *,
    now: datetime | None = None,
    preferred_start: datetime | None = None,
    preferred_end: datetime | None = None,
    sla_due_at: datetime | None = None,
) -> sf.SlotQuery:
    return sf.SlotQuery(
        now=now or at("08:00"),
        timezone=TZ,
        duration_minutes=60,
        preferred_start=preferred_start,
        preferred_end=preferred_end,
        sla_due_at=sla_due_at,
    )


def starts(slots: list[sf.Suggestion]) -> list[datetime]:
    return [s.start_at for s in slots]


def test_first_slots_follow_the_30_minute_grid_inside_working_hours() -> None:
    slots = sorted(sf.candidate_slots(tech("Ann"), query()), key=lambda s: s.start_at)
    assert starts(slots)[:3] == [at("09:00"), at("09:30"), at("10:00")]
    # The last start of a day still ends by 18:00.
    monday = [s for s in slots if s.local_day == MONDAY]
    assert monday[-1].start_at == at("17:00")
    assert monday[-1].end_at == at("18:00")


def test_slot_during_vacation_is_not_offered_but_the_next_one_is() -> None:
    """Time off 09:00-12:00: nothing starts inside it; 12:00 (touching, half-open) is fine."""
    ann = tech("Ann", time_off=[(at("09:00"), at("12:00"))])
    slots = sf.candidate_slots(ann, query())
    monday = sorted(s.start_at for s in slots if s.local_day == MONDAY)
    for s in slots:
        assert not (s.start_at < at("12:00") and at("09:00") < s.end_at)
    assert monday[0] == at("12:00")


def test_whole_day_vacation_moves_suggestion_to_the_next_day() -> None:
    ann = tech("Ann", time_off=[(at("00:00"), at("00:00", day=1))])
    best = sf.suggest([ann], query(), limit=1)
    assert best[0].start_at == at("09:00", day=1)


def test_slot_overlapping_a_visit_is_excluded_touching_is_kept() -> None:
    ann = tech("Ann", visits=[(at("10:00"), at("11:00"))])
    monday = sorted(s.start_at for s in sf.candidate_slots(ann, query()) if s.local_day == MONDAY)
    assert at("09:00") in monday  # 09:00-10:00 ends exactly when the visit starts
    assert at("09:30") not in monday  # 09:30-10:30 overlaps 10:00-11:00
    assert at("10:00") not in monday
    assert at("10:30") not in monday
    assert at("11:00") in monday  # starts exactly when the visit ends


def test_slot_in_customer_window_ranks_above_an_earlier_one() -> None:
    q = query(preferred_start=at("14:00"), preferred_end=at("16:00"))
    best = sf.suggest([tech("Ann")], q, limit=3)
    assert best[0].start_at == at("14:00")
    assert best[0].in_preferred_window is True
    assert "IN_PREFERRED_WINDOW" in best[0].reasons
    # Earlier slots outside the window rank lower.
    outside = sf.suggest([tech("Ann")], query(), limit=1)
    assert outside[0].start_at == at("09:00")
    assert outside[0].in_preferred_window is None
    assert "NO_PREFERRED_WINDOW" in outside[0].reasons


def test_slot_before_sla_deadline_ranks_above_one_after_it() -> None:
    """Deadline Tuesday 10:00. Dave works from 10:00 and is less loaded than Carl, but
    only Carl's 09:00-10:00 visit ends by the deadline, so Carl comes first."""
    carl = tech("Carl", weekly=[(1, 9 * 60, 18 * 60)], visits=[(at("12:00", 1), at("14:00", 1))])
    dave = tech("Dave", weekly=[(1, 10 * 60, 18 * 60)])
    best = sf.suggest([dave, carl], query(sla_due_at=at("10:00", day=1)), limit=2)
    assert [s.technician_name for s in best] == ["Carl", "Dave"]
    assert best[0].sla_margin_minutes == 0  # ends exactly at the deadline: still in time
    assert "BEFORE_SLA_DUE" in best[0].reasons
    assert best[1].sla_margin_minutes == -60
    assert "AFTER_SLA_DUE" in best[1].reasons


def test_less_loaded_technician_ranks_above_an_earlier_start() -> None:
    # Ann has 180 minutes of visits every weekday; Bob is free, but only from 13:00 Monday.
    busy = tech("Ann", visits=[(at("09:00", d), at("12:00", d)) for d in range(5)])
    free = tech("Bob", weekly=[(0, 13 * 60, 18 * 60)])
    best = sf.suggest([busy, free], query(), limit=2)
    assert best[0].technician_name == "Bob"
    assert best[0].load_minutes_day == 0
    assert "LEAST_LOADED" in best[0].reasons
    assert best[1].technician_name == "Ann"
    assert best[1].load_minutes_day == 180
    assert best[1].start_at == at("12:00")  # her earliest free slot; Bob's 13:00 still wins


def test_one_suggestion_per_technician_then_top_up() -> None:
    ann, bob, carl = tech("Ann"), tech("Bob"), tech("Carl")
    three = sf.suggest([ann, bob, carl], query(), limit=3)
    assert {s.technician_name for s in three} == {"Ann", "Bob", "Carl"}
    assert all(s.start_at == at("09:00") for s in three)
    only_one = sf.suggest([ann], query(), limit=3)
    assert starts(only_one) == [at("09:00"), at("09:30"), at("10:00")]


def test_past_starts_are_skipped() -> None:
    best = sf.suggest([tech("Ann")], query(now=at("10:10")), limit=1)
    assert best[0].start_at == at("10:30")


def test_accept_callback_can_refuse_a_slot() -> None:
    """The server re-checks every pick; a refused slot is replaced by the next one."""
    ann = tech("Ann")
    best = sf.suggest([ann], query(), limit=1, accept=lambda s: s.start_at != at("09:00"))
    assert best[0].start_at == at("09:30")


def test_no_availability_means_no_suggestions() -> None:
    assert sf.suggest([tech("Ann", weekly=[])], query()) == []


def test_search_stops_after_seven_days() -> None:
    slots = sf.candidate_slots(tech("Ann"), query())
    assert max(s.local_day for s in slots) == MONDAY + timedelta(days=4)  # Friday
    weekend_worker = tech("Ann", weekly=[(d, 9 * 60, 10 * 60) for d in range(7)])
    days = {s.local_day for s in sf.candidate_slots(weekend_worker, query())}
    assert days == {MONDAY + timedelta(days=i) for i in range(7)}


def test_less_loaded_day_ranks_above_an_earlier_day_of_the_same_technician() -> None:
    ann = tech("Ann", visits=[(at("09:00"), at("12:00"))])  # Monday only
    best = sf.suggest([ann], query(), limit=1)
    assert best[0].start_at == at("09:00", day=1)  # Tuesday, empty
