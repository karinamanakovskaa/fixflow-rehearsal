"""Auth and current-user schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import Role, SessionClient


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    password: str = Field(min_length=1, max_length=256)
    client: SessionClient = SessionClient.WEB


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str


class MembershipOut(BaseModel):
    membership_id: uuid.UUID
    organization_id: uuid.UUID
    organization_name: str
    organization_slug: str
    timezone: str
    role: Role


class SessionOut(BaseModel):
    client: SessionClient
    expires_at: datetime


class MeOut(BaseModel):
    user: UserOut
    memberships: list[MembershipOut]
    session: SessionOut


class LoginOut(MeOut):
    # Only for client="mobile"; web clients get an httpOnly cookie instead.
    token: str | None = None
