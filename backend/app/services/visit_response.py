"""Customer visit confirmation — the original feature of phase 14.

The customer answers the planned visit of their own request:
- CONFIRMED: "I will be there";
- CANNOT_ATTEND: "this time does not suit me", with a new preferred window (required) and
  an optional comment. The request's preferred window is replaced by the new one, so the
  Smart Slot Finder ranks slots inside it first when the dispatcher reschedules.

The answer is stored on the assignment row. A reschedule always inserts a new row and an
unassign/cancel ends the old one, so a new time always starts without an answer.
Request statuses and the transition table are not touched.

Concurrency: the request row is locked (`SELECT ... FOR UPDATE`) and then the active
assignment, in the same order as `scheduling.reschedule`, so an answer and a reschedule of
the same request run one after another. The body carries the assignment the customer saw:
if it is no longer the active one -> 409 VISIT_CHANGED. Retries are safe through the
`client_command_id` (API-03).
"""

import uuid

from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.models import Assignment, ServiceRequest
from app.models.enums import VisitResponse
from app.schemas import requests as s
from app.services import idempotency, notifications
from app.services.common import audit, utcnow
from app.services.request_access import (
    active_assignment,
    get_visible_request,
    visit_answer_denial,
)
from app.services.requests import request_detail

SCOPE = "visit.response"
AUDIT_ACTIONS = {
    VisitResponse.CONFIRMED: "visit.confirmed",
    VisitResponse.CANNOT_ATTEND: "visit.cannot_attend",
}


def _snapshot(a: Assignment) -> dict[str, object]:
    return {
        "assignment_id": a.id,
        "response": a.customer_response,
        "window_start_at": a.customer_window_start_at,
        "window_end_at": a.customer_window_end_at,
        "comment": a.customer_response_comment,
    }


def _same_answer(a: Assignment, body: s.VisitResponseIn) -> bool:
    return (
        a.customer_response == body.response.value
        and a.customer_window_start_at == body.preferred_start_at
        and a.customer_window_end_at == body.preferred_end_at
        and a.customer_response_comment == body.comment
    )


def respond(
    db: Session, ctx: OrgContext, request_id: uuid.UUID, body: s.VisitResponseIn
) -> s.RequestDetail:
    """Store the customer's answer. Only the owning customer (CustomerCtx + visibility:
    another customer or another org -> 404). Not the current visit -> 409."""

    def execute() -> s.RequestDetail:
        req: ServiceRequest = get_visible_request(db, ctx, request_id, lock=True)
        assignment = active_assignment(db, req, lock=True)
        now = utcnow()
        denial = visit_answer_denial(req, assignment, now)
        if denial is not None:
            raise denial
        if assignment is None or assignment.id != body.assignment_id:
            raise ApiError(
                409,
                "VISIT_CHANGED",
                "This visit was moved or removed. Reload the request to see the current one.",
                {"current_assignment_id": str(assignment.id) if assignment else None},
            )
        if body.response is VisitResponse.CANNOT_ATTEND and (
            body.preferred_start_at is None or body.preferred_start_at <= now
        ):
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "The new preferred time must be in the future",
                # Same shape as FastAPI validation errors, so clients map it to the field.
                {
                    "errors": [
                        {
                            "loc": ["body", "preferred_start_at"],
                            "msg": "The new preferred time must be in the future",
                            "type": "value_error",
                        }
                    ]
                },
            )
        if _same_answer(assignment, body):
            # The same answer again (e.g. a double click with a new id): nothing changes.
            return request_detail(db, ctx, req)

        before = {
            **_snapshot(assignment),
            "preferred_start_at": req.preferred_start_at,
            "preferred_end_at": req.preferred_end_at,
        }
        assignment.customer_response = body.response.value
        assignment.customer_response_at = now
        assignment.customer_response_comment = body.comment
        assignment.customer_window_start_at = body.preferred_start_at
        assignment.customer_window_end_at = body.preferred_end_at
        if body.response is VisitResponse.CANNOT_ATTEND:
            req.preferred_start_at = body.preferred_start_at
            req.preferred_end_at = body.preferred_end_at
        req.updated_at = now
        db.flush()
        audit(
            db,
            ctx,
            AUDIT_ACTIONS[body.response],
            "assignment",
            assignment.id,
            before,
            {
                **_snapshot(assignment),
                "request_id": req.id,
                "visit_start_at": assignment.start_at,
                "visit_end_at": assignment.end_at,
                "preferred_start_at": req.preferred_start_at,
                "preferred_end_at": req.preferred_end_at,
            },
        )
        notifications.visit_responded(db, ctx, req, assignment)
        db.flush()
        return request_detail(db, ctx, req)

    return idempotency.run(
        db,
        ctx,
        scope=SCOPE,
        key=body.client_command_id,
        payload={
            "request_id": request_id,
            "assignment_id": body.assignment_id,
            "response": body.response.value,
            "preferred_start_at": body.preferred_start_at,
            "preferred_end_at": body.preferred_end_at,
            "comment": body.comment,
        },
        execute=execute,
        out_model=s.RequestDetail,
    )
