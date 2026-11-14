"""Request dependencies: current session, organization context and role checks.

Every org-scoped endpoint depends on `get_org_context`, which on *every* request:
1. authenticates the session (cookie for web, `Authorization: Bearer` for mobile);
2. reads the explicitly selected org from the `X-Org-Id` header (ROLE-02, AUTH-03);
3. verifies an active membership in an active organization, else 404 (no existence leak).

Role checks are layered on top with `require_roles(...)` -> 403.

CSRF: browsers cannot send the custom `X-Org-Id` header cross-site without a CORS
preflight, which our allowlist rejects; so cookie-authenticated unsafe requests from a
foreign site cannot reach org endpoints. Login and logout (no org) check `Origin`.
"""

import ipaddress
import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Header, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.context import AuthContext, OrgContext
from app.core.errors import ApiError
from app.db import get_db
from app.models import Organization, OrganizationMembership
from app.models.enums import Role
from app.services.auth import resolve_session

DbSession = Annotated[Session, Depends(get_db)]


def client_ip(request: Request) -> str | None:
    """Peer IP address, or None if it is not a valid IP (e.g. in-process test clients)."""
    host = request.client.host if request.client else None
    if host is None:
        return None
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return None


def request_id_of(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _own_origin(request: Request) -> str | None:
    """Origin of the API itself as the browser addressed it: scheme + `Host` header.

    Used so that pages served by the API (Swagger UI at /docs) can call login/logout.
    The browser sets `Host` to the address it is talking to, so a page on another site
    always has an `Origin` that differs from this value.
    """
    host = request.headers.get("host")
    if not host:
        return None
    return f"{request.url.scheme}://{host}".lower()


def check_origin(request: Request) -> None:
    """Reject browser requests from foreign origins (login/logout).

    Allowed: no `Origin` header (non-browser clients such as the mobile app), an origin
    in the CORS allowlist, or the API's own origin (same scheme, host and port).
    """
    origin = request.headers.get("origin")
    if origin is None:
        return
    if origin in get_settings().cors_origin_list:
        return
    if origin.lower() == _own_origin(request):
        return
    raise ApiError(403, "ORIGIN_NOT_ALLOWED", "Request origin is not allowed")


def _extract_token(request: Request) -> str | None:
    auth = request.headers.get("authorization")
    if auth:
        scheme, _, value = auth.partition(" ")
        if scheme.lower() != "bearer" or not value.strip():
            raise ApiError(401, "UNAUTHENTICATED", "Malformed Authorization header")
        return value.strip()
    return request.cookies.get(get_settings().session_cookie_name)


def get_auth(request: Request, db: DbSession) -> AuthContext:
    token = _extract_token(request)
    if not token:
        raise ApiError(401, "UNAUTHENTICATED", "Authentication required")
    session, user = resolve_session(db, token)
    return AuthContext(
        session=session, user=user, request_id=request_id_of(request), ip=client_ip(request)
    )


Auth = Annotated[AuthContext, Depends(get_auth)]


def get_org_context(
    auth: Auth,
    db: DbSession,
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
) -> OrgContext:
    if not x_org_id:
        raise ApiError(400, "ORG_HEADER_REQUIRED", "X-Org-Id header is required")
    try:
        org_id = uuid.UUID(x_org_id)
    except ValueError as exc:
        raise ApiError(400, "ORG_HEADER_INVALID", "X-Org-Id must be a UUID") from exc

    row = db.execute(
        select(Organization, OrganizationMembership)
        .join(OrganizationMembership, OrganizationMembership.organization_id == Organization.id)
        .where(
            Organization.id == org_id,
            Organization.is_active.is_(True),
            OrganizationMembership.user_id == auth.user.id,
            OrganizationMembership.is_active.is_(True),
        )
    ).first()
    if row is None:
        # Same answer for "no such org" and "not your org": existence is not revealed.
        raise ApiError(404, "ORG_NOT_FOUND", "Organization not found")
    org, membership = row
    return OrgContext(auth=auth, org=org, membership=membership)


OrgCtx = Annotated[OrgContext, Depends(get_org_context)]


def get_org_context_header_or_query(
    auth: Auth,
    db: DbSession,
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
    org_id: Annotated[
        str | None,
        Query(description="Org id for clients that cannot send X-Org-Id (EventSource, <img>)"),
    ] = None,
) -> OrgContext:
    """Like `get_org_context`, but the org may also come from `?org_id=`.

    Only for read-only GET endpoints that browsers open without custom headers: the live
    event stream and file content. The session and the membership are checked exactly as
    in `get_org_context` (it is called with the chosen value).
    """
    if x_org_id and org_id and x_org_id != org_id:
        raise ApiError(400, "ORG_MISMATCH", "X-Org-Id and org_id name different organizations")
    return get_org_context(auth, db, x_org_id or org_id)


OrgCtxHeaderOrQuery = Annotated[OrgContext, Depends(get_org_context_header_or_query)]


def require_roles(*roles: Role) -> Callable[[OrgContext], OrgContext]:
    allowed = frozenset(roles)

    def dependency(ctx: OrgCtx) -> OrgContext:
        if ctx.role not in allowed:
            raise ApiError(
                403,
                "FORBIDDEN_ROLE",
                "Your role in this organization does not allow this action",
                {"role": ctx.role.value, "allowed": sorted(r.value for r in allowed)},
            )
        return ctx

    return dependency


AdminCtx = Annotated[OrgContext, Depends(require_roles(Role.ADMIN))]
StaffCtx = Annotated[OrgContext, Depends(require_roles(Role.DISPATCHER, Role.ADMIN))]
CustomerCtx = Annotated[OrgContext, Depends(require_roles(Role.CUSTOMER))]
# Schedules: staff see every technician, a technician only themselves (checked in the service).
ScheduleCtx = Annotated[
    OrgContext, Depends(require_roles(Role.DISPATCHER, Role.ADMIN, Role.TECHNICIAN))
]
# Inventory items: staff manage/read, technicians read (to pick materials); customers 403.
InventoryReadCtx = Annotated[
    OrgContext, Depends(require_roles(Role.DISPATCHER, Role.ADMIN, Role.TECHNICIAN))
]
TechnicianCtx = Annotated[OrgContext, Depends(require_roles(Role.TECHNICIAN))]


def idempotency_key(
    key: Annotated[
        str | None,
        Header(
            alias="Idempotency-Key",
            min_length=8,
            max_length=128,
            pattern=r"^[A-Za-z0-9_.:-]+$",
            description="Optional client command id. A retry with the same key and the same "
            "body returns the original response; another body -> 409 IDEMPOTENCY_KEY_REUSED.",
        ),
    ] = None,
) -> str | None:
    return key


IdempotencyKeyHeader = Annotated[str | None, Depends(idempotency_key)]
