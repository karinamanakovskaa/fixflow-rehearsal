"""Helpers on top of the hand-written transition table in `lifecycle_rules.py`.

The table itself is never duplicated here; these functions only query it.
"""

from app.domain import lifecycle_rules as rules


def transitions_from(from_status: str) -> list[str]:
    """Target statuses reachable from `from_status` by *some* role, in stable order."""
    return sorted(to for (frm, to) in rules.ALLOWED_TRANSITIONS if frm == from_status)


def roles_for(from_status: str, to_status: str) -> frozenset[str]:
    return rules.ALLOWED_TRANSITIONS.get((from_status, to_status), frozenset())


def is_known_transition(from_status: str, to_status: str) -> bool:
    return (from_status, to_status) in rules.ALLOWED_TRANSITIONS


def note_required(from_status: str, to_status: str) -> bool:
    return (from_status, to_status) in rules.NOTE_REQUIRED


def is_final(status: str) -> bool:
    return status in rules.FINAL_STATUSES
