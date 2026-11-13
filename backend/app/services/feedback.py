"""Customer rating of a closed request (WEB-02).

One rating per request (`UNIQUE(request_id)` in the database). It is given together with
closing (`TransitionIn.feedback`, same transaction as the close) or later on a CLOSED
request that has no rating yet (`POST /requests/{id}/feedback`). Two parallel ratings:
the UNIQUE constraint lets exactly one insert succeed, the other gets 409.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.core.errors import ApiError
from app.models import Feedback, ServiceRequest
from app.models.enums import RequestStatus, Role
from app.schemas.requests import FeedbackIn, FeedbackOut
from app.services import events
from app.services.common import audit
from app.services.request_access import get_visible_request

FEEDBACK_EXISTS = "FEEDBACK_EXISTS"


def feedback_of(db: Session, organization_id: uuid.UUID, request_id: uuid.UUID) -> Feedback | None:
    return db.scalar(
        select(Feedback).where(
            Feedback.organization_id == organization_id, Feedback.request_id == request_id
        )
    )


def feedback_out(row: Feedback | None) -> FeedbackOut | None:
    if row is None:
        return None
    return FeedbackOut(rating=row.rating, comment=row.comment, created_at=row.created_at)


def can_rate(db: Session, ctx: OrgContext, req: ServiceRequest) -> bool:
    """The customer of this request may rate it now (used by `allowed_actions`)."""
    return (
        ctx.role is Role.CUSTOMER
        and req.customer_membership_id == ctx.membership.id
        and req.status == RequestStatus.CLOSED
        and feedback_of(db, ctx.org_id, req.id) is None
    )


def add_feedback(db: Session, ctx: OrgContext, req: ServiceRequest, body: FeedbackIn) -> Feedback:
    """Insert the rating and its audit event. Does NOT commit (the caller does)."""
    if ctx.role is not Role.CUSTOMER or req.customer_membership_id != ctx.membership.id:
        raise ApiError(403, "FEEDBACK_FORBIDDEN", "Only the customer of this request can rate it")
    if feedback_of(db, ctx.org_id, req.id) is not None:
        raise ApiError(409, FEEDBACK_EXISTS, "This request has already been rated")
    row = Feedback(
        organization_id=ctx.org_id,
        request_id=req.id,
        customer_membership_id=ctx.membership.id,
        rating=body.rating,
        comment=body.comment,
    )
    db.add(row)
    audit(
        db,
        ctx,
        "request.feedback",
        "service_request",
        req.id,
        None,
        {"rating": body.rating, "has_comment": bool(body.comment)},
    )
    return row


def rate(db: Session, ctx: OrgContext, request_id: uuid.UUID, body: FeedbackIn) -> ServiceRequest:
    """`POST /requests/{id}/feedback`: rate an own CLOSED request once."""
    req = get_visible_request(db, ctx, request_id, lock=True)
    if req.status != RequestStatus.CLOSED:
        raise ApiError(
            409,
            "REQUEST_NOT_CLOSED",
            "Only a closed request can be rated",
            {"status": req.status},
        )
    add_feedback(db, ctx, req, body)
    events.request_changed(db, req, "feedback")
    try:
        db.flush()
        db.commit()
    except IntegrityError as exc:  # a parallel rating won the UNIQUE(request_id) race
        db.rollback()
        raise ApiError(409, FEEDBACK_EXISTS, "This request has already been rated") from exc
    return req
