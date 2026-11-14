"""Request timeline (COMM-07): one chronological list built from the stored facts.

Sources: status history (creation is its first row, the completion note is part of the
COMPLETED row), triage audit events, notes, assignments, estimate versions and material
usage, uploaded files, the customer's rating (feedback).
A customer does not see internal notes, triage reasons, duplicate marks or estimate drafts
(COMM-01). Priority/category changes are shown to them without the dispatcher's reason.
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
    ServiceCategory,
    ServiceRequest,
    TechnicianProfile,
    User,
    WorkNote,
)
from app.models.enums import EstimateStatus, NoteVisibility, Role
from app.schemas.requests import TimelineEntry
from app.services import files

TRIAGE_ACTIONS = ("request.triage_updated", "request.duplicate_marked")
VISIT_ANSWER_ACTIONS = ("visit.confirmed", "visit.cannot_attend")


def _names(db: Session, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not user_ids:
        return {}
    rows = db.execute(select(User.id, User.full_name).where(User.id.in_(user_ids))).all()
    return {uid: name for uid, name in rows}


_PRIORITY_TEXT = {"LOW": "Low", "NORMAL": "Normal", "HIGH": "High"}


def _note_summary(kind: str) -> str:
    """'Note' for a plain note (never 'Note note'), otherwise e.g. 'Blocker note'."""
    return "Note" if kind == "NOTE" else f"{kind.replace('_', ' ').capitalize()} note"


def _category_name(db: Session, ctx: OrgContext, value: Any) -> str:
    try:
        category_id = uuid.UUID(str(value))
    except ValueError:
        return "?"
    name = db.scalar(
        select(ServiceCategory.name).where(
            ServiceCategory.id == category_id, ServiceCategory.organization_id == ctx.org_id
        )
    )
    return name or "?"


def _triage_changes(
    db: Session, ctx: OrgContext, before: dict[str, Any], after: dict[str, Any]
) -> list[tuple[str, str, str, str]]:
    """(kind, label, old, new) for every field a triage changed. The reason is not part of it."""
    changes: list[tuple[str, str, str, str]] = []
    old_p, new_p = str(before.get("priority")), str(after.get("priority"))
    if old_p != new_p:
        changes.append(
            (
                "PRIORITY_CHANGED",
                "Priority",
                _PRIORITY_TEXT.get(old_p, old_p),
                _PRIORITY_TEXT.get(new_p, new_p),
            )
        )
    old_c, new_c = before.get("category_id"), after.get("category_id")
    if str(old_c) != str(new_c):
        changes.append(
            (
                "CATEGORY_CHANGED",
                "Category",
                _category_name(db, ctx, old_c),
                _category_name(db, ctx, new_c),
            )
        )
    return changes


def _visit_answer_entries(
    db: Session, ctx: OrgContext, assignment_ids: list[uuid.UUID]
) -> list[tuple[datetime, str, uuid.UUID | None, str, dict[str, Any]]]:
    """Phase 14: every answer of the customer to a visit, shown to all roles (the comment
    was written by the customer for the company, so it is not internal)."""
    if not assignment_ids:
        return []
    out: list[tuple[datetime, str, uuid.UUID | None, str, dict[str, Any]]] = []
    for e in db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.organization_id == ctx.org_id,
            AuditEvent.object_type == "assignment",
            AuditEvent.object_id.in_([str(a) for a in assignment_ids]),
            AuditEvent.action.in_(VISIT_ANSWER_ACTIONS),
        )
        .order_by(AuditEvent.created_at)
    ).all():
        after = e.after or {}
        details = {
            "assignment_id": after.get("assignment_id"),
            "visit_start_at": after.get("visit_start_at"),
            "visit_end_at": after.get("visit_end_at"),
            "response": after.get("response"),
            "window_start_at": after.get("window_start_at"),
            "window_end_at": after.get("window_end_at"),
            "comment": after.get("comment"),
        }
        if e.action == "visit.confirmed":
            out.append(
                (e.created_at, "VISIT_CONFIRMED", e.actor_user_id, "Visit confirmed", details)
            )
        else:
            out.append(
                (
                    e.created_at,
                    "VISIT_RESCHEDULE_ASKED",
                    e.actor_user_id,
                    "Asked to reschedule the visit",
                    details,
                )
            )
    return out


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
        if e.action != "request.triage_updated":
            if not is_customer:
                raw.append(
                    (
                        e.created_at,
                        "DUPLICATE_MARKED",
                        e.actor_user_id,
                        "Marked as a duplicate",
                        {"before": e.before, "after": e.after},
                    )
                )
            continue
        changes = _triage_changes(db, ctx, e.before or {}, e.after or {})
        if is_customer:
            # The customer sees what changed (the SLA deadline depends on it), never the
            # dispatcher's internal reason.
            for kind, label, old, new in changes:
                raw.append(
                    (
                        e.created_at,
                        kind,
                        e.actor_user_id,
                        f"{label} changed: {old} → {new}",
                        {"from": old, "to": new},
                    )
                )
            continue
        summary = "; ".join(f"{label} changed: {old} → {new}" for _, label, old, new in changes)
        raw.append(
            (
                e.created_at,
                "TRIAGE_UPDATED",
                e.actor_user_id,
                summary or "Category/priority changed",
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
                _note_summary(n.kind),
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

    raw.extend(_visit_answer_entries(db, ctx, [a.id for a, _ in assignments]))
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
