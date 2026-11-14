"""The single entry point for request status changes (LIFE-01..09).

`transition()` runs in one database transaction:

1. lock the request row (`SELECT ... FOR UPDATE`) inside the caller's visibility scope;
2. check the move against the hand-written table in `domain/lifecycle_rules.py`
   (unknown move -> 409, role not allowed -> 403);
3. check ownership: a technician must hold the active assignment; a customer only ever
   sees their own requests (others are 404 before we get here);
4. check reason / resolution note requirements (-> 422);
5. run the extra conditions of later phases (estimate, completion evidence);
6. update status + timestamps + the active assignment, append status history and an
   audit event, commit.

`allowed_actions()` uses the very same `check_transition()` so the UI never offers an
action the server would refuse (LIFE-09).
"""

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.domain import lifecycle
from app.domain import lifecycle_rules as rules
from app.models import Assignment, RequestStatusHistory, ServiceRequest
from app.models.enums import AssignmentStatus, EstimateStatus, RequestStatus, Role
from app.schemas.requests import AllowedAction, TransitionIn
from app.services import feedback, files, notifications, sla
from app.services.assets import add_asset_history
from app.services.common import audit, utcnow
from app.services.estimates import current_sent_estimate, start_blocked_by_estimate
from app.services.request_access import (
    active_assignment,
    get_visible_request,
    technician_profile_id,
    visit_answer_denial,
)

STAFF_ROLES = frozenset({Role.DISPATCHER, Role.ADMIN})

# Status of the active assignment after the request moves to the given status.
_ASSIGNMENT_STATUS_AFTER: dict[str, AssignmentStatus] = {
    RequestStatus.ACCEPTED: AssignmentStatus.ACCEPTED,
    RequestStatus.IN_PROGRESS: AssignmentStatus.IN_PROGRESS,
    RequestStatus.BLOCKED: AssignmentStatus.BLOCKED,
    RequestStatus.COMPLETED: AssignmentStatus.COMPLETED,
    RequestStatus.CANCELED: AssignmentStatus.CANCELED,
}

# Moves that the asset history records (ASSET-04: results of work on the equipment).
_ASSET_HISTORY_STATUSES = frozenset(
    {RequestStatus.COMPLETED, RequestStatus.REOPENED, RequestStatus.CLOSED, RequestStatus.CANCELED}
)


@dataclass(frozen=True)
class Actor:
    role: Role
    technician_id: uuid.UUID | None


def check_transition(
    actor: Actor,
    from_status: str,
    to_status: str,
    assignment: Assignment | None,
    *,
    via_assignment: bool = False,
) -> ApiError | None:
    """Why `actor` may not move a visible request from `from_status` to `to_status`, or None.

    `via_assignment=True` only from `services/scheduling.py`, which validates the slot and
    the technician and creates the assignment in the same transaction.
    """
    if to_status == RequestStatus.SCHEDULED and not via_assignment:
        # TRIAGED -> SCHEDULED needs a valid slot and technician: the assignment endpoint
        # performs it together with creating the assignment (LIFE-02).
        return ApiError(
            409,
            "USE_ASSIGNMENT_ENDPOINT",
            "A request is scheduled by assigning a technician, not by a status change",
        )
    if not lifecycle.is_known_transition(from_status, to_status):
        return ApiError(
            409,
            "ILLEGAL_TRANSITION",
            f"Cannot move a request from {from_status} to {to_status}",
            {
                "from_status": from_status,
                "to_status": to_status,
                "allowed_targets": lifecycle.transitions_from(from_status),
            },
        )
    if not rules.can_transition(from_status, to_status, actor.role.value):
        return ApiError(
            403,
            "TRANSITION_FORBIDDEN_FOR_ROLE",
            f"Your role cannot move a request from {from_status} to {to_status}",
            {
                "from_status": from_status,
                "to_status": to_status,
                "role": actor.role.value,
                "allowed_roles": sorted(lifecycle.roles_for(from_status, to_status)),
            },
        )
    if actor.role is Role.TECHNICIAN and (
        assignment is None
        or actor.technician_id is None
        or assignment.technician_id != actor.technician_id
    ):
        return ApiError(
            403,
            "NOT_ASSIGNED_TECHNICIAN",
            "Only the technician assigned to this request can do this",
        )
    return None


def actor_of(db: Session, ctx: OrgContext) -> Actor:
    return Actor(role=ctx.role, technician_id=technician_profile_id(db, ctx))


# --- extension points of later phases -------------------------------------------------


COMPLETION_NOTE_MIN_LENGTH = 20


def _check_estimate_approved(db: Session, request: ServiceRequest) -> None:
    """ACCEPTED -> IN_PROGRESS: a sent estimate must be APPROVED first (EST-04).

    No estimate, only a draft, or only withdrawn versions -> work may start.
    """
    blocked = start_blocked_by_estimate(db, request)
    if blocked is not None:
        raise blocked


def _check_completion_evidence(
    db: Session, assignment: Assignment | None, body: TransitionIn
) -> None:
    """IN_PROGRESS -> COMPLETED (LIFE-05).

    - final note: the `note` of this transition, at least 20 characters (stored in the
      status history and shown in the timeline);
    - materials: every write-off already changed stock and created its usage row in one
      transaction (`services/inventory.py`), so there is nothing half-recorded to check;
    - photo: at least one valid image uploaded by the assigned technician during this
      visit (`files.has_completion_photo`); images are validated with Pillow on upload.
    """
    if body.note is None or len(body.note) < COMPLETION_NOTE_MIN_LENGTH:
        raise ApiError(
            422,
            "COMPLETION_NOTE_REQUIRED",
            f"Completing a request needs a final note of at least "
            f"{COMPLETION_NOTE_MIN_LENGTH} characters",
            {"min_length": COMPLETION_NOTE_MIN_LENGTH},
        )
    if not files.has_completion_photo(db, assignment):
        raise ApiError(
            422,
            "COMPLETION_PHOTO_REQUIRED",
            "Completing a request needs at least one photo of the work from this visit",
        )


def _check_extra_conditions(
    db: Session,
    request: ServiceRequest,
    assignment: Assignment | None,
    from_status: str,
    body: TransitionIn,
) -> None:
    to_status = body.to_status.value
    if (from_status, to_status) == (RequestStatus.ACCEPTED, RequestStatus.IN_PROGRESS):
        _check_estimate_approved(db, request)
    if to_status == RequestStatus.COMPLETED:
        _check_completion_evidence(db, assignment, body)


# --- the transition ---------------------------------------------------------------------


def transition(
    db: Session, ctx: OrgContext, request_id: uuid.UUID, body: TransitionIn
) -> ServiceRequest:
    """`POST /requests/{id}/transitions`: lock, check, change, commit."""
    req = get_visible_request(db, ctx, request_id, lock=True)
    from_status = req.status

    if body.expected_status is not None and body.expected_status.value != from_status:
        raise ApiError(
            409,
            "STATUS_CHANGED",
            "The request status has changed; reload it and try again",
            {"expected_status": body.expected_status.value, "current_status": from_status},
        )

    assignment = active_assignment(db, req, lock=True)
    apply_transition(db, ctx, req, assignment, body)
    if assignment is not None and body.to_status is RequestStatus.TRIAGED:
        # LIFE-03: the technician declined or the dispatcher unassigned the visit.
        event: notifications.AssignmentEvent = (
            "assignment.declined" if ctx.role is Role.TECHNICIAN else "assignment.unassigned"
        )
        notifications.assignment_event(db, ctx, event, req, assignment)
    else:
        # COMM-03 (completion, rework) + live update; same transaction as the change.
        notifications.request_transitioned(db, ctx, req, from_status)
    db.commit()
    return req


def apply_transition(
    db: Session,
    ctx: OrgContext,
    req: ServiceRequest,
    assignment: Assignment | None,
    body: TransitionIn,
    *,
    via_assignment: bool = False,
) -> None:
    """Validate and apply one move of a request that the caller has already locked
    (`get_visible_request(lock=True)`), together with its active assignment.

    Writes status, timestamps, the assignment status, history, audit and asset history.
    Does NOT commit: the caller commits once, so a multi-step command (reschedule =
    unassign + assign) is still a single transaction.
    """
    from_status = req.status
    to_status = body.to_status.value
    actor = actor_of(db, ctx)
    denial = check_transition(
        actor, from_status, to_status, assignment, via_assignment=via_assignment
    )
    if denial is not None:
        raise denial

    if rules.reason_required(from_status, to_status, ctx.role.value) and not body.reason:
        raise ApiError(
            422, "REASON_REQUIRED", f"A reason is required for {from_status} -> {to_status}"
        )
    if lifecycle.note_required(from_status, to_status) and not body.note:
        raise ApiError(
            422,
            "NOTE_REQUIRED",
            f"A resolution note is required for {from_status} -> {to_status}",
        )
    if body.feedback is not None and not (
        to_status == RequestStatus.CLOSED and ctx.role is Role.CUSTOMER
    ):
        raise ApiError(
            422,
            "FEEDBACK_NOT_ALLOWED",
            "A rating can only be given by the customer when closing the request",
        )
    _check_extra_conditions(db, req, assignment, from_status, body)

    now = utcnow()
    req.status = to_status
    if to_status == RequestStatus.COMPLETED:
        req.completed_at = now
    if to_status == RequestStatus.CLOSED:
        req.closed_at = now

    assignment_before = assignment.status if assignment is not None else None
    if assignment is not None:
        if to_status == RequestStatus.TRIAGED:
            # LIFE-03: decline (technician) or unassign (staff) frees the time slot;
            # the assignment row stays as history.
            assignment.status = (
                AssignmentStatus.DECLINED.value
                if ctx.role is Role.TECHNICIAN
                else AssignmentStatus.UNASSIGNED.value
            )
            assignment.ended_reason = body.reason
        elif to_status in _ASSIGNMENT_STATUS_AFTER:
            assignment.status = _ASSIGNMENT_STATUS_AFTER[to_status].value
            if to_status == RequestStatus.CANCELED:
                assignment.ended_reason = body.reason

    db.add(
        RequestStatusHistory(
            organization_id=ctx.org_id,
            request_id=req.id,
            from_status=from_status,
            to_status=to_status,
            actor_user_id=ctx.user_id,
            reason=body.reason,
            note=body.note,
        )
    )
    after: dict[str, object] = {"status": to_status, "reason": body.reason}
    if assignment is not None:
        after["assignment_id"] = assignment.id
        after["assignment_status"] = assignment.status
    audit(
        db,
        ctx,
        "request.transition",
        "service_request",
        req.id,
        {"status": from_status, "assignment_status": assignment_before},
        after,
    )
    if body.feedback is not None:
        # WEB-02: the rating is saved in the same transaction as the close.
        feedback.add_feedback(db, ctx, req, body.feedback)
    # SLA-05: completion/cancellation freeze the result, rework continues the clock.
    sla.status_changed(db, req, from_status, actor_user_id=ctx.user_id, at=now)
    if req.asset_id is not None and to_status in _ASSET_HISTORY_STATUSES:
        summary = f"{req.title}: {from_status} -> {to_status}"
        if body.reason:
            summary += f" ({body.reason})"
        add_asset_history(
            db,
            organization_id=ctx.org_id,
            asset_id=req.asset_id,
            request_id=req.id,
            event_type=f"REQUEST_{to_status}",
            summary=summary,
            actor_user_id=ctx.user_id,
            occurred_at=now,
        )


# --- what the current user may do --------------------------------------------------------


def allowed_actions(
    db: Session, ctx: OrgContext, req: ServiceRequest, assignment: Assignment | None
) -> list[AllowedAction]:
    actor = actor_of(db, ctx)
    actions: list[AllowedAction] = []
    for target in lifecycle.transitions_from(req.status):
        if check_transition(actor, req.status, target, assignment) is not None:
            continue
        if (req.status, target) == (
            RequestStatus.ACCEPTED,
            RequestStatus.IN_PROGRESS,
        ) and start_blocked_by_estimate(db, req) is not None:
            continue  # EST-04: same check as `_check_estimate_approved`
        actions.append(
            AllowedAction(
                action="transition",
                to_status=RequestStatus(target),
                reason_required=rules.reason_required(req.status, target, ctx.role.value),
                note_required=lifecycle.note_required(req.status, target)
                or target == RequestStatus.COMPLETED,
                photo_required=target == RequestStatus.COMPLETED,
            )
        )
    if not lifecycle.is_final(req.status):
        actions.append(AllowedAction(action="add_note"))
    if (
        ctx.role is Role.TECHNICIAN
        and req.status == RequestStatus.IN_PROGRESS
        and assignment is not None
        and assignment.technician_id == actor.technician_id
    ):
        actions.append(AllowedAction(action="use_material"))
    # Assignment commands (phase 4) use the same checks as `services/scheduling.py`.
    if (
        check_transition(
            actor, req.status, RequestStatus.SCHEDULED, assignment, via_assignment=True
        )
        is None
    ):
        actions.append(AllowedAction(action="assign", to_status=RequestStatus.SCHEDULED))
    if (
        ctx.role in STAFF_ROLES
        and assignment is not None
        and check_transition(actor, req.status, RequestStatus.TRIAGED, assignment) is None
    ):
        actions.append(
            AllowedAction(
                action="reschedule", to_status=RequestStatus.SCHEDULED, reason_required=True
            )
        )
    if ctx.role in STAFF_ROLES and not lifecycle.is_final(req.status):
        actions.append(AllowedAction(action="triage", reason_required=True))
        actions.append(AllowedAction(action="mark_duplicate"))
        actions.append(AllowedAction(action="add_triage_note"))
    if ctx.role is Role.CUSTOMER and not lifecycle.is_final(req.status):
        # EST-03: same conditions as `estimates.decide` (own request, waiting version).
        current = current_sent_estimate(db, req)
        if current is not None and current.status == EstimateStatus.AWAITING_APPROVAL:
            actions.append(AllowedAction(action="decide_estimate", reason_required=True))
    # Phase 14: same check as `visit_response.respond` (own request, visit not started).
    # Customers only see their own requests, so the role check is enough here.
    if ctx.role is Role.CUSTOMER and visit_answer_denial(req, assignment, utcnow()) is None:
        actions.append(AllowedAction(action="respond_visit"))
    if feedback.can_rate(db, ctx, req):
        actions.append(AllowedAction(action="rate"))
    return actions
