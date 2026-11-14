"""Allowed status transitions for service requests (spec LIFE-01..07).
Written by hand; used by the transition service.
Ownership checks (only the ASSIGNED technician, only the customer's OWN request)
and extra conditions (photo, final note >= 20 chars, approved estimate)
are enforced in the transition service, not here.
The checks that used to live in `if __name__ == "__main__"` are now pytest tests in
`tests/test_lifecycle_rules.py`."""

CUSTOMER = "CUSTOMER"
DISPATCHER = "DISPATCHER"
ADMIN = "ADMIN"
TECHNICIAN = "TECHNICIAN"
STAFF = frozenset({DISPATCHER, ADMIN})

# (from_status, to_status) -> roles that may do this transition
ALLOWED_TRANSITIONS: dict[tuple[str, str], frozenset[str]] = {
    # main line
    ("SUBMITTED", "TRIAGED"): STAFF,
    ("TRIAGED", "SCHEDULED"): STAFF,
    ("SCHEDULED", "ACCEPTED"): frozenset({TECHNICIAN}),
    ("ACCEPTED", "IN_PROGRESS"): frozenset({TECHNICIAN}),
    ("IN_PROGRESS", "COMPLETED"): frozenset({TECHNICIAN}),
    ("COMPLETED", "CLOSED"): frozenset({CUSTOMER}) | STAFF,
    # back to triage: technician declines or dispatcher unassigns (before work starts)
    ("SCHEDULED", "TRIAGED"): frozenset({TECHNICIAN}) | STAFF,
    ("ACCEPTED", "TRIAGED"): frozenset({TECHNICIAN}) | STAFF,
    # blocked and back
    ("IN_PROGRESS", "BLOCKED"): frozenset({TECHNICIAN}),
    ("BLOCKED", "IN_PROGRESS"): frozenset({TECHNICIAN}),
    # rework
    ("COMPLETED", "REOPENED"): frozenset({CUSTOMER}),
    ("REOPENED", "TRIAGED"): STAFF,
    # cancel
    ("SUBMITTED", "CANCELED"): frozenset({CUSTOMER}) | STAFF,
    ("TRIAGED", "CANCELED"): STAFF,
    ("SCHEDULED", "CANCELED"): STAFF,
}

# transitions where EVERY role must give a reason
REASON_REQUIRED: frozenset[tuple[str, str]] = frozenset(
    {
        ("IN_PROGRESS", "BLOCKED"),
        ("COMPLETED", "REOPENED"),
        ("TRIAGED", "CANCELED"),
        ("SCHEDULED", "CANCELED"),
    }
)

# transitions where only dispatcher/admin must give a reason (customer does not)
STAFF_REASON_REQUIRED: frozenset[tuple[str, str]] = frozenset(
    {
        ("SUBMITTED", "CANCELED"),
        ("COMPLETED", "CLOSED"),
    }
)

# transitions that require a resolution note
NOTE_REQUIRED: frozenset[tuple[str, str]] = frozenset(
    {
        ("BLOCKED", "IN_PROGRESS"),
    }
)

FINAL_STATUSES = frozenset({"CLOSED", "CANCELED"})


def can_transition(from_status: str, to_status: str, role: str) -> bool:
    return role in ALLOWED_TRANSITIONS.get((from_status, to_status), frozenset())


def reason_required(from_status: str, to_status: str, role: str) -> bool:
    key = (from_status, to_status)
    return key in REASON_REQUIRED or (key in STAFF_REASON_REQUIRED and role in STAFF)
