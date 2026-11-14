"""Per-request identity: who is calling, and in which organization."""

import uuid
from dataclasses import dataclass

from app.models import AuthSession, Organization, OrganizationMembership, User
from app.models.enums import Role


@dataclass(frozen=True)
class AuthContext:
    session: AuthSession
    user: User
    request_id: str | None
    ip: str | None


@dataclass(frozen=True)
class OrgContext:
    auth: AuthContext
    org: Organization
    membership: OrganizationMembership

    @property
    def user(self) -> User:
        return self.auth.user

    @property
    def user_id(self) -> uuid.UUID:
        return self.auth.user.id

    @property
    def org_id(self) -> uuid.UUID:
        return self.org.id

    @property
    def role(self) -> Role:
        return Role(self.membership.role)
