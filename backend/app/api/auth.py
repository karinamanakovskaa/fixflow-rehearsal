"""Login, logout and the current user (AUTH-01, AUTH-02, AUTH-04)."""

from fastapi import APIRouter, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Auth, DbSession, check_origin, client_ip, request_id_of
from app.core.config import get_settings
from app.models import AuthSession, Organization, OrganizationMembership, User
from app.models.enums import Role, SessionClient
from app.schemas.auth import LoginIn, LoginOut, MembershipOut, MeOut, SessionOut, UserOut
from app.services import auth as auth_service

router = APIRouter(tags=["auth"])


def _active_memberships(db: Session, user: User) -> list[MembershipOut]:
    rows = db.execute(
        select(OrganizationMembership, Organization)
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .where(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.is_active.is_(True),
            Organization.is_active.is_(True),
        )
        .order_by(Organization.name)
    ).all()
    return [
        MembershipOut(
            membership_id=m.id,
            organization_id=o.id,
            organization_name=o.name,
            organization_slug=o.slug,
            timezone=o.timezone,
            role=Role(m.role),
        )
        for m, o in rows
    ]


def _me(db: Session, user: User, session: AuthSession) -> MeOut:
    return MeOut(
        user=UserOut.model_validate(user),
        memberships=_active_memberships(db, user),
        session=SessionOut(client=SessionClient(session.client), expires_at=session.expires_at),
    )


@router.post("/auth/login", response_model=LoginOut)
def login(body: LoginIn, request: Request, response: Response, db: DbSession) -> LoginOut:
    """Sign in. Web gets an httpOnly cookie; mobile gets a bearer token in the body."""
    check_origin(request)
    result = auth_service.login(
        db,
        email=body.email,
        password=body.password,
        client=body.client,
        ip=client_ip(request),
        request_id=request_id_of(request),
    )
    me = _me(db, result.user, result.session)
    if body.client is SessionClient.WEB:
        settings = get_settings()
        response.set_cookie(
            settings.session_cookie_name,
            result.token,
            max_age=settings.session_ttl_hours * 3600,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="lax",
            path="/",
        )
        return LoginOut(**me.model_dump())
    return LoginOut(**me.model_dump(), token=result.token)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, auth: Auth, db: DbSession) -> Response:
    """Revoke the current session (and clear the web cookie)."""
    check_origin(request)
    auth_service.logout(db, auth.session, request_id=auth.request_id, ip=auth.ip)
    response = Response(status_code=204)
    response.delete_cookie(get_settings().session_cookie_name, path="/")
    return response


@router.get("/me", response_model=MeOut)
def me(auth: Auth, db: DbSession) -> MeOut:
    """Current user, active memberships (org + role) and session expiry."""
    return _me(db, auth.user, auth.session)
