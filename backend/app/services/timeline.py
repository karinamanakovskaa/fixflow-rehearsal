"""Request timeline (COMM-07): one chronological list built from the stored facts.

Sources: status history (creation is its first row), triage audit events, notes and
assignments. Estimates, materials, evidence and feedback join here in phases 5-6.
A customer does not see internal notes or internal triage events (COMM-01).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import OrgContext
from app.models import (
    Assignment,
    AuditEvent,
    OrganizationMembership,
    RequestStatusHistory,
    ServiceRequest,
    TechnicianProfile,
    User,
    WorkNote,
)
from app.models.enums import NoteVisibility, Role
from app.schemas.requests import TimelineEntry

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
