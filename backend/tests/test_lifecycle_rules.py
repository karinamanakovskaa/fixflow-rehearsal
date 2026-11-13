"""Unit tests of the hand-written transition table (`app/domain/lifecycle_rules.py`).

The first group are the checks that used to live in the module's `__main__` block.
The second group compares the table with an independent restatement of LIFE-01..07,
for every (from, to, role) combination: 10 x 10 statuses x 4 roles.
"""

import itertools
from datetime import date

import pytest

from app.domain import lifecycle
from app.domain import lifecycle_rules as rules
from app.domain.lifecycle_rules import (
    ADMIN,
    ALLOWED_TRANSITIONS,
    CUSTOMER,
    DISPATCHER,
    FINAL_STATUSES,
    TECHNICIAN,
    can_transition,
    reason_required,
)
from app.domain.pm_schedule import next_occurrence, occurrence
from app.models.enums import RequestStatus, Role

# --- checks moved from the draft's __main__ block -----------------------------------------


def test_table_has_exactly_15_transitions() -> None:
    assert len(ALLOWED_TRANSITIONS) == 15


def test_draft_checks() -> None:
    assert can_transition("SUBMITTED", "TRIAGED", DISPATCHER)
    assert not can_transition("SUBMITTED", "TRIAGED", CUSTOMER)
    assert can_transition("SCHEDULED", "ACCEPTED", TECHNICIAN)
    assert not can_transition("CLOSED", "TRIAGED", ADMIN)  # final status
    assert can_transition("COMPLETED", "REOPENED", CUSTOMER)
    assert not can_transition("SUBMITTED", "IN_PROGRESS", ADMIN)  # no skipping
    assert not can_transition("TRIAGED", "CANCELED", CUSTOMER)  # customer cancels only SUBMITTED
    assert reason_required("SUBMITTED", "CANCELED", DISPATCHER)
    assert not reason_required("SUBMITTED", "CANCELED", CUSTOMER)


def test_final_statuses_have_no_outgoing_transitions() -> None:
    assert all(from_ not in FINAL_STATUSES for (from_, _) in ALLOWED_TRANSITIONS)


# --- the table against the spec -----------------------------------------------------------

C, D, A, T = CUSTOMER, DISPATCHER, ADMIN, TECHNICIAN

# LIFE-01..07, written out again from the spec text, independently of the module.
SPEC: dict[tuple[str, str], set[str]] = {
    ("SUBMITTED", "TRIAGED"): {D, A},  # LIFE-02
    ("TRIAGED", "SCHEDULED"): {D, A},  # LIFE-02 (via assignment)
    ("SCHEDULED", "ACCEPTED"): {T},  # LIFE-02
    ("ACCEPTED", "IN_PROGRESS"): {T},  # LIFE-04
    ("IN_PROGRESS", "COMPLETED"): {T},  # LIFE-05
    ("COMPLETED", "CLOSED"): {C, D, A},  # LIFE-06
    ("SCHEDULED", "TRIAGED"): {T, D, A},  # LIFE-03 decline / unassign
    ("ACCEPTED", "TRIAGED"): {T, D, A},  # LIFE-03
    ("IN_PROGRESS", "BLOCKED"): {T},  # LIFE-04 (+ product decision: only the technician)
    ("BLOCKED", "IN_PROGRESS"): {T},  # LIFE-04
    ("COMPLETED", "REOPENED"): {C},  # LIFE-06
    ("REOPENED", "TRIAGED"): {D, A},  # LIFE-06
    ("SUBMITTED", "CANCELED"): {C, D, A},  # LIFE-07
    ("TRIAGED", "CANCELED"): {D, A},  # LIFE-07
    ("SCHEDULED", "CANCELED"): {D, A},  # LIFE-07
}
STATUSES = [s.value for s in RequestStatus]
ROLES = [r.value for r in Role]


def test_table_covers_all_known_statuses_and_roles() -> None:
    used = {s for pair in ALLOWED_TRANSITIONS for s in pair}
    assert used <= set(STATUSES)
    assert set().union(*ALLOWED_TRANSITIONS.values()) <= set(ROLES)


@pytest.mark.parametrize(
    ("from_status", "to_status", "role"), list(itertools.product(STATUSES, STATUSES, ROLES))
)
def test_every_combination_matches_the_spec(from_status: str, to_status: str, role: str) -> None:
    expected = role in SPEC.get((from_status, to_status), set())
    assert can_transition(from_status, to_status, role) is expected


def test_reason_rules() -> None:
    # Every role must give a reason.
    for pair in [
        ("IN_PROGRESS", "BLOCKED"),
        ("COMPLETED", "REOPENED"),
        ("TRIAGED", "CANCELED"),
        ("SCHEDULED", "CANCELED"),
    ]:
        assert all(reason_required(*pair, role) for role in ROLES)
    # Staff must give a reason, the customer does not (LIFE-06, LIFE-07).
    for pair in [("SUBMITTED", "CANCELED"), ("COMPLETED", "CLOSED")]:
        assert reason_required(*pair, DISPATCHER)
        assert reason_required(*pair, ADMIN)
        assert not reason_required(*pair, CUSTOMER)
    # Nothing else needs a reason.
    with_reason = rules.REASON_REQUIRED | rules.STAFF_REASON_REQUIRED
    for pair in set(ALLOWED_TRANSITIONS) - with_reason:
        assert not any(reason_required(*pair, role) for role in ROLES)


def test_note_rule() -> None:
    assert lifecycle.note_required("BLOCKED", "IN_PROGRESS")
    assert [p for p in ALLOWED_TRANSITIONS if lifecycle.note_required(*p)] == [
        ("BLOCKED", "IN_PROGRESS")
    ]


def test_rule_sets_are_immutable() -> None:
    assert isinstance(rules.STAFF, frozenset)
    assert not hasattr(rules.STAFF, "add")
    assert all(isinstance(v, frozenset) for v in ALLOWED_TRANSITIONS.values())


def test_helpers() -> None:
    assert lifecycle.transitions_from("SUBMITTED") == ["CANCELED", "TRIAGED"]
    assert lifecycle.transitions_from("CLOSED") == []
    assert lifecycle.is_final("CANCELED") and not lifecycle.is_final("COMPLETED")
    assert lifecycle.roles_for("COMPLETED", "REOPENED") == {CUSTOMER}


# --- preventive maintenance dates (asset page "next planned service") ---------------------


def test_weekly_next_occurrence() -> None:
    first = date(2026, 11, 2)  # Monday
    assert next_occurrence(first, "WEEKLY", date(2026, 10, 1)) == first
    assert next_occurrence(first, "WEEKLY", first) == first
    assert next_occurrence(first, "WEEKLY", date(2026, 11, 3)) == date(2026, 11, 9)
    assert next_occurrence(first, "WEEKLY", date(2026, 11, 9)) == date(2026, 11, 9)


def test_monthly_next_occurrence_clamps_to_month_end() -> None:
    first = date(2026, 1, 31)
    assert occurrence(first, "MONTHLY", 1) == date(2026, 2, 28)
    assert occurrence(first, "MONTHLY", 2) == date(2026, 3, 31)
    assert next_occurrence(first, "MONTHLY", date(2026, 2, 1)) == date(2026, 2, 28)
    assert next_occurrence(first, "MONTHLY", date(2026, 3, 1)) == date(2026, 3, 31)
    assert next_occurrence(first, "MONTHLY", date(2026, 12, 31)) == date(2026, 12, 31)
    assert next_occurrence(first, "MONTHLY", date(2027, 1, 1)) == date(2027, 1, 31)


def test_unknown_frequency_is_rejected() -> None:
    with pytest.raises(ValueError):
        next_occurrence(date(2026, 1, 1), "DAILY", date(2026, 2, 1))
