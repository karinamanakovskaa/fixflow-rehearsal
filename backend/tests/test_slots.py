"""The author's checks of `domain/slots.py` (formerly its `__main__` block), same values."""

from app.domain.slots import free_slots, overlaps


def test_partial_overlap() -> None:
    assert overlaps(540, 600, 570, 630) is True  # 9:00-10:00 and 9:30-10:30


def test_touching_intervals_do_not_overlap() -> None:
    assert overlaps(540, 600, 600, 660) is False


def test_interval_ending_at_the_start_does_not_overlap() -> None:
    assert overlaps(540, 600, 480, 540) is False


def test_interval_inside_another_overlaps() -> None:
    assert overlaps(540, 720, 600, 630) is True


def test_free_one_hour_windows_around_unsorted_busy_blocks() -> None:
    # day 9-18, busy 10-11 and 13-15, need 1 hour
    assert free_slots(540, 1080, [(780, 900), (600, 660)], 60) == [
        (540, 600),
        (660, 780),
        (900, 1080),
    ]


def test_window_shorter_than_duration_is_skipped() -> None:
    # need 2 hours: the 9-10 window is too short
    assert free_slots(540, 1080, [(600, 660), (780, 900)], 120) == [(660, 780), (900, 1080)]


def test_empty_day_is_one_window() -> None:
    assert free_slots(540, 1080, [], 60) == [(540, 1080)]


def test_overlapping_busy_blocks() -> None:
    # busy blocks overlap: 10-12 and 11-13
    assert free_slots(540, 1080, [(600, 720), (660, 780)], 60) == [(540, 600), (780, 1080)]


def test_busy_block_inside_another() -> None:
    # one busy block inside another: 10-13 and 10:30-11:00
    assert free_slots(540, 1080, [(600, 780), (630, 660)], 60) == [(540, 600), (780, 1080)]
