"""Notification hooks (COMM-03/04).

Phase 4 calls `assignment_event()` everywhere an assignment changes (assign, reschedule,
unassign, decline), inside the same transaction as the change. Phase 5 fills it in.
"""

from typing import Literal

from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.models import Assignment, ServiceRequest

AssignmentEvent = Literal[
    "assignment.created",
    "assignment.rescheduled",
    "assignment.unassigned",
    "assignment.declined",
]


def assignment_event(
    db: Session,
    ctx: OrgContext,
    event: AssignmentEvent,
    request: ServiceRequest,
    assignment: Assignment | None,
) -> None:
    """Notify the people concerned about an assignment change.

    TODO(phase 5, COMM-03/04): insert `Notification` rows scoped to recipient + org
    (technician on assign/reschedule/unassign; dispatchers on decline; the customer when
    a visit is scheduled or moved) and publish them to the org SSE channel.
    """
