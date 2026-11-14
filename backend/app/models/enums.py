"""Enumerations shared by models, schemas and services.

Stored in PostgreSQL as text guarded by CHECK constraints (see `base.enum_check`).
Allowed lifecycle *transitions* live in `app/domain/lifecycle_rules.py`; this module only
lists the states.
"""

from enum import StrEnum


class Role(StrEnum):
    CUSTOMER = "CUSTOMER"
    DISPATCHER = "DISPATCHER"
    ADMIN = "ADMIN"
    TECHNICIAN = "TECHNICIAN"


class SessionClient(StrEnum):
    WEB = "web"
    MOBILE = "mobile"


class Priority(StrEnum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"


class RequestStatus(StrEnum):
    SUBMITTED = "SUBMITTED"
    TRIAGED = "TRIAGED"
    SCHEDULED = "SCHEDULED"
    ACCEPTED = "ACCEPTED"
    IN_PROGRESS = "IN_PROGRESS"
    BLOCKED = "BLOCKED"
    COMPLETED = "COMPLETED"
    REOPENED = "REOPENED"
    CLOSED = "CLOSED"
    CANCELED = "CANCELED"


class AssignmentStatus(StrEnum):
    SCHEDULED = "SCHEDULED"
    ACCEPTED = "ACCEPTED"
    IN_PROGRESS = "IN_PROGRESS"
    BLOCKED = "BLOCKED"
    COMPLETED = "COMPLETED"
    DECLINED = "DECLINED"
    UNASSIGNED = "UNASSIGNED"
    CANCELED = "CANCELED"


class VisitResponse(StrEnum):
    """The customer's answer to a planned visit (phase 14, stored on the assignment)."""

    CONFIRMED = "CONFIRMED"
    CANNOT_ATTEND = "CANNOT_ATTEND"


# Assignments in these statuses occupy the technician's time (SCHED-03).
ACTIVE_ASSIGNMENT_STATUSES = (
    AssignmentStatus.SCHEDULED,
    AssignmentStatus.ACCEPTED,
    AssignmentStatus.IN_PROGRESS,
    AssignmentStatus.BLOCKED,
)


class AssetStatus(StrEnum):
    ACTIVE = "ACTIVE"
    OUT_OF_SERVICE = "OUT_OF_SERVICE"
    RETIRED = "RETIRED"


class EstimateStatus(StrEnum):
    DRAFT = "DRAFT"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    SUPERSEDED = "SUPERSEDED"


class PlanFrequency(StrEnum):
    WEEKLY = "WEEKLY"
    MONTHLY = "MONTHLY"


class NoteVisibility(StrEnum):
    PUBLIC = "PUBLIC"
    INTERNAL = "INTERNAL"


class FileKind(StrEnum):
    """Why an image was uploaded (COMM-05, REQ-01, LIFE-05)."""

    REQUEST = "REQUEST"  # customer's photo of the problem, at most 3 per request
    EVIDENCE = "EVIDENCE"  # technician's photo of the work (needed to complete, LIFE-05)
    NOTE = "NOTE"  # attachment of a work note (COMM-02)


class SlaStatus(StrEnum):
    """SLA-04: state of the working-time clock of a request."""

    ON_TRACK = "ON_TRACK"
    AT_RISK = "AT_RISK"  # at most 25% of the budget is left
    OVERDUE = "OVERDUE"  # the deadline has passed


class SlaEventKind(StrEnum):
    """What happened to the SLA clock of a request (SLA-03, SLA-05)."""

    STARTED = "STARTED"  # request created
    PAUSED = "PAUSED"  # an estimate waits for the customer's approval
    RESUMED = "RESUMED"  # the customer decided / the estimate was withdrawn
    PRIORITY_CHANGED = "PRIORITY_CHANGED"  # new budget, used time stays
    STOPPED = "STOPPED"  # completed or canceled: the result is frozen
    REOPENED = "REOPENED"  # rework requested: the clock continues
