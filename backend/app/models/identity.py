"""Organizations, users, memberships, sessions, login attempts, audit events."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import (
    Base,
    IdMixin,
    OrgScopedMixin,
    TimestampMixin,
    enum_check,
    org_unique,
)
from app.models.enums import Role, SessionClient


class Organization(IdMixin, TimestampMixin, Base):
    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    # IANA timezone used to display times and to compute working hours (DATA-03).
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, server_default="Asia/Bishkek")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="KGS")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    __table_args__ = (CheckConstraint("currency = 'KGS'", name="currency_kgs"),)


class User(IdMixin, TimestampMixin, Base):
    """A person. Global (not org-owned); access to an org comes from a membership."""

    __tablename__ = "users"

    # Always stored lowercase (CHECK below), so a plain UNIQUE is case-insensitive.
    email: Mapped[str] = mapped_column(String(254), nullable=False, unique=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32))
    # argon2id hash; the plain password is never stored or logged.
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    # Global switch (CLI only). Org admins disable memberships instead (ORG-04).
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)


class OrganizationMembership(OrgScopedMixin, Base):
    """User X has role R in organization O. One role per membership."""

    __tablename__ = "organization_memberships"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    __table_args__ = (
        org_unique(),
        UniqueConstraint("organization_id", "user_id"),
        enum_check("role", Role),
    )


class AuthSession(IdMixin, Base):
    """A login session. Only the SHA-256 hash of the opaque token is stored."""

    __tablename__ = "sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    client: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoke_reason: Mapped[str | None] = mapped_column(String(64))

    __table_args__ = (
        enum_check("client", SessionClient),
        CheckConstraint("expires_at > created_at", name="expires_after_created"),
    )


class LoginAttempt(IdMixin, Base):
    """Every login attempt; the rate limiter counts recent failures here (SEC-03)."""

    __tablename__ = "login_attempts"

    email_normalized: Mapped[str] = mapped_column(String(254), nullable=False)
    ip: Mapped[str | None] = mapped_column(INET)
    succeeded: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_login_attempts_email_created", "email_normalized", "created_at"),
        Index("ix_login_attempts_ip_created", "ip", "created_at"),
    )


class AuditEvent(IdMixin, Base):
    """Immutable audit trail (ORG-05, AUTH-05). A DB trigger forbids UPDATE and DELETE.

    `organization_id` is NULL only for auth events that cannot be tied to an org
    (e.g. a failed login with an unknown email).
    """

    __tablename__ = "audit_events"

    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), index=True
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    object_type: Mapped[str] = mapped_column(String(64), nullable=False)
    object_id: Mapped[str | None] = mapped_column(String(64))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    request_id: Mapped[str | None] = mapped_column(String(64))
    ip: Mapped[str | None] = mapped_column(INET)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_audit_events_org_created", "organization_id", "created_at"),
        Index("ix_audit_events_object", "object_type", "object_id"),
    )
