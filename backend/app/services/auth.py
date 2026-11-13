"""Login, logout, session lookup and revocation (AUTH-01..05, SEC-03).

All state lives in PostgreSQL (sessions, login_attempts, audit_events), so every API
worker sees the same sessions and the same rate-limit counters.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import (
    hash_password,
    hash_token,
    new_session_token,
    password_needs_rehash,
    verify_password,
)
from app.models import AuthSession, LoginAttempt, OrganizationMembership, User
from app.models.enums import SessionClient
from app.services.audit import record_user_event

logger = logging.getLogger("fixflow.auth")


def normalize_email(email: str) -> str:
    return email.strip().lower()


@dataclass(frozen=True)
class LoginResult:
    token: str
    session: AuthSession
    user: User


def _now() -> datetime:
    return datetime.now(UTC)


def _recent_failures(
    db: Session, since: datetime, *, email: str, ip: str | None
) -> tuple[int, int]:
    by_email = db.scalar(
        select(func.count())
        .select_from(LoginAttempt)
        .where(
            LoginAttempt.email_normalized == email,
            LoginAttempt.succeeded.is_(False),
            LoginAttempt.created_at > since,
        )
    )
    by_ip = 0
    if ip is not None:
        by_ip = (
            db.scalar(
                select(func.count())
                .select_from(LoginAttempt)
                .where(
                    LoginAttempt.ip == ip,
                    LoginAttempt.succeeded.is_(False),
                    LoginAttempt.created_at > since,
                )
            )
            or 0
        )
    return by_email or 0, by_ip


def _has_active_membership(db: Session, user_id: uuid.UUID) -> bool:
    found = db.scalar(
        select(OrganizationMembership.id)
        .where(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.is_active.is_(True),
        )
        .limit(1)
    )
    return found is not None


def login(
    db: Session,
    *,
    email: str,
    password: str,
    client: SessionClient,
    ip: str | None,
    request_id: str | None,
) -> LoginResult:
    settings = get_settings()
    email_n = normalize_email(email)
    now = _now()

    # Serialize attempts for one email across all workers, so parallel guesses cannot
    # all slip under the limit. The lock is released at commit/rollback.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(email_n, 0))))

    since = now - timedelta(minutes=settings.login_rate_window_minutes)
    by_email, by_ip = _recent_failures(db, since, email=email_n, ip=ip)
    if by_email >= settings.login_rate_limit_per_email or by_ip >= settings.login_rate_limit_per_ip:
        db.add(LoginAttempt(email_normalized=email_n, ip=ip, succeeded=False))
        user_id = db.scalar(select(User.id).where(User.email == email_n))
        record_user_event(
            db,
            user_id=user_id,
            actor_user_id=None,
            action="auth.login_rate_limited",
            after={"email": email_n},
            request_id=request_id,
            ip=ip,
        )
        db.commit()
        logger.warning("login rate limited", extra={"fields": {"request_id": request_id}})
        raise ApiError(
            429,
            "RATE_LIMITED",
            "Too many failed login attempts. Try again later.",
            {"retry_after_seconds": settings.login_rate_window_minutes * 60},
        )

    user = db.scalar(select(User).where(User.email == email_n))
    password_ok = verify_password(user.password_hash if user else None, password)

    failure: tuple[str, str, str] | None = None  # (reason, code, message)
    if user is None or not password_ok:
        failure = ("bad_credentials", "INVALID_CREDENTIALS", "Invalid email or password")
    elif not user.is_active:
        failure = ("user_disabled", "ACCOUNT_DISABLED", "This account is disabled")
    elif not _has_active_membership(db, user.id):
        failure = (
            "no_active_membership",
            "ACCOUNT_DISABLED",
            "This account has no active organization membership",
        )

    if failure is not None:
        reason, code, message = failure
        db.add(LoginAttempt(email_normalized=email_n, ip=ip, succeeded=False))
        record_user_event(
            db,
            user_id=user.id if user else None,
            actor_user_id=None,
            action="auth.login_failed",
            after={"email": email_n, "reason": reason},
            request_id=request_id,
            ip=ip,
        )
        db.commit()
        raise ApiError(401, code, message)

    assert user is not None  # noqa: S101 - narrowed above
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    token = new_session_token()
    session = AuthSession(
        user_id=user.id,
        token_hash=hash_token(token),
        client=client.value,
        created_at=now,
        expires_at=now + timedelta(hours=settings.session_ttl_hours),
    )
    db.add(session)
    db.add(LoginAttempt(email_normalized=email_n, ip=ip, succeeded=True))
    db.commit()
    return LoginResult(token=token, session=session, user=user)


def resolve_session(db: Session, token: str) -> tuple[AuthSession, User]:
    """Find the session for a raw token or raise 401 with a precise code."""
    row = db.execute(
        select(AuthSession, User)
        .join(User, User.id == AuthSession.user_id)
        .where(AuthSession.token_hash == hash_token(token))
    ).first()
    if row is None:
        raise ApiError(401, "UNAUTHENTICATED", "Authentication required")
    session, user = row
    if session.revoked_at is not None:
        raise ApiError(401, "SESSION_REVOKED", "Session has been revoked; please sign in again")
    if session.expires_at <= _now():
        raise ApiError(401, "SESSION_EXPIRED", "Session has expired; please sign in again")
    if not user.is_active:
        raise ApiError(401, "ACCOUNT_DISABLED", "This account is disabled")
    return session, user


def logout(db: Session, session: AuthSession, *, request_id: str | None, ip: str | None) -> None:
    db.execute(
        update(AuthSession)
        .where(AuthSession.id == session.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=func.now(), revoke_reason="logout")
    )
    record_user_event(
        db,
        user_id=session.user_id,
        actor_user_id=session.user_id,
        action="auth.logout",
        after={"session_id": str(session.id), "client": session.client},
        request_id=request_id,
        ip=ip,
    )
    db.commit()


def revoke_all_sessions(
    db: Session,
    *,
    user_id: uuid.UUID,
    reason: str,
    actor_user_id: uuid.UUID | None,
    request_id: str | None,
    ip: str | None,
) -> int:
    """Revoke every live session of a user and audit it. Caller commits."""
    revoked = db.scalars(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=func.now(), revoke_reason=reason)
        .returning(AuthSession.id)
    ).all()
    # Written before memberships change, so it also lands in the org being left.
    record_user_event(
        db,
        user_id=user_id,
        actor_user_id=actor_user_id,
        action="auth.sessions_revoked",
        after={"reason": reason, "count": len(revoked)},
        request_id=request_id,
        ip=ip,
    )
    return len(revoked)
