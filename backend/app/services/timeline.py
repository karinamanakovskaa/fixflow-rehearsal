"""Request timeline (COMM-07): one chronological list built from the stored facts.

Sources: status history (creation is its first row, the completion note is part of the
COMPLETED row), triage audit events, notes, assignments, estimate versions and material
usage, uploaded files, the customer's rating (feedback).
A customer does not see internal notes, internal triage events or estimate drafts (COMM-01).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.domain.money import format_kgs
from app.models import (
    Assignment,
    AuditEvent,
    Estimate,
    Feedback,
    InventoryItem,
    MaterialUsage,
    OrganizationMembership,
    RequestStatusHistory,
    ServiceRequest,
    TechnicianProfile,
    User,
    WorkNote,
)
from app.models.enums import EstimateStatus, NoteVisibility, Role
from app.schemas.requests import TimelineEntry
from app.services import files

TRIAGE_ACTIONS = ("request.triage_updated", "request.duplicate_marked")


def _names(db: Session, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not user_ids:
        return {}
    rows = db.execute(select(User.id, User.full_name).where(User.id.in_(user_ids))).all()
    return {uid: name for uid, name in rows}


def build_timeline(db: Session, ctx: OrgContext, req: ServiceRequest) -> list[TimelineEntry]:
    is_customer = ctx.role is Role.CUSTOMER
    raw: list[tuple[datetime, str, uuid.UUID | None, str, dict[str, Any]]] = []

    history = db.scalars(
        select(RequestStatusHistory)
        .where(
            RequestStatusHistory.organization_id == ctx.org_id,
            RequestStatusHistory.request_id == req.id,
        )
        .order_by(RequestStatusHistory.created_at, RequestStatusHistory.id)
    ).all()
    for h in history:
        if h.from_status is None:
            raw.append((h.created_at, "CREATED", h.actor_user_id, "Request submitted", {}))
            continue
        details: dict[str, Any] = {"from_status": h.from_status, "to_status": h.to_status}
        if h.reason:
            details["reason"] = h.reason
        if h.note:
            details["note"] = h.note
        summary = f"Status {h.from_status} -> {h.to_status}"
        raw.append((h.created_at, "STATUS_CHANGED", h.actor_user_id, summary, details))

    if not is_customer:
        events = db.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.organization_id == ctx.org_id,
                AuditEvent.object_type == "service_request",
                AuditEvent.object_id == str(req.id),
                AuditEvent.action.in_(TRIAGE_ACTIONS),
            )
            .order_by(AuditEvent.created_at)
        ).all()
        for e in events:
            if e.action == "request.triage_updated":
                kind, summary = "TRIAGE_UPDATED", "Category/priority changed"
            else:
                kind, summary = "DUPLICATE_MARKED", "Marked as a duplicate"
            raw.append(
                (
                    e.created_at,
                    kind,
                    e.actor_user_id,
                    summary,
                    {"before": e.before, "after": e.after},
                )
            )

    notes_stmt = select(WorkNote).where(
        WorkNote.organization_id == ctx.org_id, WorkNote.request_id == req.id
    )
    if is_customer:
        notes_stmt = notes_stmt.where(WorkNote.visibility == NoteVisibility.PUBLIC.value)
    for n in db.scalars(notes_stmt).all():
        raw.append(
            (
                n.created_at,
                "NOTE",
                n.author_user_id,
                f"{n.kind.title()} note",
                {"note_id": str(n.id), "visibility": n.visibility, "body": n.body},
            )
        )

    assignments = db.execute(
        select(Assignment, User.full_name)
        .join(TechnicianProfile, TechnicianProfile.id == Assignment.technician_id)
        .join(OrganizationMembership, OrganizationMembership.id == TechnicianProfile.membership_id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(Assignment.organization_id == ctx.org_id, Assignment.request_id == req.id)
    ).all()
    for a, tech_name in assignments:
        raw.append(
            (
                a.created_at,
                "ASSIGNED",
                a.assigned_by_user_id,
                f"Assigned to {tech_name}",
                {
                    "assignment_id": str(a.id),
                    "technician_name": tech_name,
                    "start_at": a.start_at.isoformat(),
                    "end_at": a.end_at.isoformat(),
                    "status": a.status,
                },
            )
        )

    raw.extend(_estimate_entries(db, ctx, req, is_customer=is_customer))
    raw.extend(_material_entries(db, ctx, req))
    raw.extend(_file_entries(db, ctx, req))
    rating = db.scalar(
        select(Feedback).where(
            Feedback.organization_id == ctx.org_id, Feedback.request_id == req.id
        )
    )
    if rating is not None:
        author = db.scalar(
            select(OrganizationMembership.user_id).where(
                OrganizationMembership.id == rating.customer_membership_id
            )
        )
        raw.append(
            (
                rating.created_at,
                "FEEDBACK",
                author,
                f"Rated {rating.rating} of 5",
                {"rating": rating.rating, "comment": rating.comment},
            )
        )

    names = _names(db, {actor for _, _, actor, _, _ in raw if actor is not None})
    raw.sort(key=lambda item: item[0])
    return [
        TimelineEntry(
            at=at,
            kind=kind,
            actor_name=names.get(actor) if actor else None,
            summary=summary,
            details=details,
        )
        for at, kind, actor, summary, details in raw
    ]


Raw = tuple[datetime, str, uuid.UUID | None, str, dict[str, Any]]

_FILE_SUMMARY = {
    "REQUEST": "Photo of the problem added",
    "EVIDENCE": "Photo of the work added",
    "NOTE": "Attachment added",
}


def _file_entries(db: Session, ctx: OrgContext, req: ServiceRequest) -> list[Raw]:
    """Uploaded images the caller may see (same rule as the files endpoint)."""
    return [
        (
            f.created_at,
            "FILE_ADDED",
            f.uploaded_by_user_id,
            _FILE_SUMMARY.get(f.kind.value, "File added"),
            {
                "file_id": str(f.id),
                "kind": f.kind.value,
                "note_id": str(f.note_id) if f.note_id else None,
                "content_url": f.content_url,
            },
        )
        for f in files.list_request_files(db, ctx, req)
    ]


def _estimate_entries(
    db: Session, ctx: OrgContext, req: ServiceRequest, *, is_customer: bool
) -> list[Raw]:
    """Estimate versions (EST-06): drafted (staff only), sent, decided, superseded."""
    out: list[Raw] = []
    estimates = db.scalars(
        select(Estimate).where(
            Estimate.organization_id == ctx.org_id, Estimate.request_id == req.id
        )
    ).all()
    for e in estimates:
        base = {"estimate_id": str(e.id), "version": e.version, "total": format_kgs(e.total_tyiyn)}
        if not is_customer:
            out.append(
                (
                    e.created_at,
                    "ESTIMATE_DRAFTED",
                    e.created_by_user_id,
                    f"Estimate v{e.version} drafted",
                    base,
                )
            )
        if e.submitted_at is not None:
            out.append(
                (
                    e.submitted_at,
                    "ESTIMATE_SENT",
                    e.created_by_user_id,
                    f"Estimate v{e.version} sent for approval",
                    base,
                )
            )
        if e.decided_at is not None:
            kind = (
                "ESTIMATE_APPROVED" if e.status == EstimateStatus.APPROVED else "ESTIMATE_REJECTED"
            )
            details = {**base, "reason": e.rejection_reason} if e.rejection_reason else base
            verb = "approved" if kind == "ESTIMATE_APPROVED" else "rejected"
            out.append(
                (e.decided_at, kind, e.decided_by_user_id, f"Estimate v{e.version} {verb}", details)
            )
        if e.status == EstimateStatus.SUPERSEDED and (
            e.submitted_at is not None or not is_customer
        ):
            out.append(
                (
                    e.updated_at,
                    "ESTIMATE_SUPERSEDED",
                    None,
                    f"Estimate v{e.version} superseded",
                    base,
                )
            )
    return out


def _material_entries(db: Session, ctx: OrgContext, req: ServiceRequest) -> list[Raw]:
    """Materials written off to the request (INV-03), with the price at the time of use."""
    rows = db.execute(
        select(MaterialUsage, InventoryItem)
        .join(InventoryItem, InventoryItem.id == MaterialUsage.item_id)
        .where(MaterialUsage.organization_id == ctx.org_id, MaterialUsage.request_id == req.id)
    ).all()
    return [
        (
            u.created_at,
            "MATERIAL_USED",
            u.created_by_user_id,
            f"Used {u.quantity} {i.unit} of {i.name}",
            {
                "usage_id": str(u.id),
                "item_code": i.code,
                "quantity": u.quantity,
                "unit_price": format_kgs(u.unit_price_tyiyn),
                "total": format_kgs(u.total_tyiyn),
            },
        )
        for u, i in rows
    ]
