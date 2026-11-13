"""Occurrence dates of a preventive-maintenance plan (PM-01, ASSET-05).

WEEKLY: every 7 days from `first_date`. MONTHLY: the same day of every month from
`first_date`; a day that does not exist in a month (e.g. the 31st) falls on the last day
of that month, and the following months return to the original day.
"""

import calendar
from datetime import date, timedelta


def _add_months(start: date, months: int) -> date:
    month_index = start.month - 1 + months
    year = start.year + month_index // 12
    month = month_index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def occurrence(first_date: date, frequency: str, n: int) -> date:
    """The n-th occurrence (0-based)."""
    if n < 0:
        raise ValueError("n must be >= 0")
    if frequency == "WEEKLY":
        return first_date + timedelta(weeks=n)
    if frequency == "MONTHLY":
        return _add_months(first_date, n)
    raise ValueError(f"unknown frequency {frequency!r}")


def next_occurrence(first_date: date, frequency: str, today: date) -> date:
    """The first occurrence on or after `today`."""
    if today <= first_date:
        return first_date
    if frequency == "WEEKLY":
        n = -(-(today - first_date).days // 7)  # ceil division
        return occurrence(first_date, frequency, n)
    if frequency == "MONTHLY":
        n = (today.year - first_date.year) * 12 + (today.month - first_date.month)
        candidate = occurrence(first_date, frequency, n)
        return candidate if candidate >= today else occurrence(first_date, frequency, n + 1)
    raise ValueError(f"unknown frequency {frequency!r}")
