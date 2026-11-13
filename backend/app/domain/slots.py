"""Smart Slot Finder building blocks: free windows of a technician within one day.

Moved from the author's draft without changing the logic; the checks that lived in
`if __name__ == "__main__"` are now pytest tests in `tests/test_slots.py`.

Time is minutes from the start of the day (9:00 = 540, 18:00 = 1080).
Intervals are half-open [start, end): a 9:00-10:00 visit and a 10:00-11:00 visit do NOT
overlap.
"""


def overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    """True if the intervals [a_start, a_end) and [b_start, b_end) overlap."""
    return a_start < b_end and b_start < a_end


def free_slots(
    day_start: int, day_end: int, busy: list[tuple[int, int]], duration: int
) -> list[tuple[int, int]]:
    """Free gaps inside the working day that are at least `duration` minutes long.
    `busy` holds the occupied intervals; they may come in any order and may overlap."""
    result = []  # the windows found so far
    cursor = day_start  # the "finger" starts at the beginning of the day
    for start, end in sorted(busy):  # walk the busy intervals in order
        if start - cursor >= duration:  # enough time from the finger to this busy block?
            result.append((cursor, start))  # yes - that is a free window
        cursor = max(cursor, end)  # the finger only moves forward, never back
    if day_end - cursor >= duration:  # after the last visit until the end of the day
        result.append((cursor, day_end))
    return result
