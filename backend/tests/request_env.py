"""A ready-made world for request/asset API tests (phase 3).

Org A: admin, dispatcher, two technicians, two customers; a category, a property and an
asset for each customer. Org B: admin, customer `multi` (who is DISPATCHER in A), one
category, property and asset. Tokens are created lazily and cached (argon2 is slow).
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy.orm import Session

from app.models import (
    Asset,
    Organization,
    Property,
    ServiceCategory,
    ServiceRequest,
    TechnicianProfile,
    User,
)
from app.models.enums import Role
from tests.factories import (
    World,
    add_member,
    headers,
    login_token,
    make_asset,
    make_category,
    make_property,
    make_request,
    make_user,
    make_world,
    technician_of,
)
from tests.images import png

API = "/api/v1"
# LIFE-05: completing a request needs a final note of at least 20 characters.
FINAL_NOTE = "Replaced the valve, tested for leaks: OK"


@dataclass
class Env:
    client: TestClient
    db: Session
    w: World
    customer2_a: User
    technician2_a: User
    tech_a: TechnicianProfile
    tech2_a: TechnicianProfile
    category_a: ServiceCategory
    property_a: Property
    asset_a: Asset
    property_a2: Property
    asset_a2: Asset
    category_b: ServiceCategory
    property_b: Property
    asset_b: Asset
    _tokens: dict[str, str] = field(default_factory=dict)

    def h(self, user: User, org: Organization | None = None) -> dict[str, str]:
        """Auth headers of `user` in `org` (org A by default)."""
        if user.email not in self._tokens:
            self._tokens[user.email] = login_token(self.client, user.email)
        return headers(self._tokens[user.email], (org or self.w.org_a).id)

    # Shortcuts for the usual actors in org A.
    @property
    def admin(self) -> dict[str, str]:
        return self.h(self.w.admin_a)

    @property
    def dispatcher(self) -> dict[str, str]:
        return self.h(self.w.dispatcher_a)

    @property
    def technician(self) -> dict[str, str]:
        return self.h(self.w.technician_a)

    @property
    def customer(self) -> dict[str, str]:
        return self.h(self.w.customer_a)

    @property
    def customer2(self) -> dict[str, str]:
        return self.h(self.customer2_a)

    def request(
        self,
        status: str = "SUBMITTED",
        *,
        title: str = "Air conditioner leaks",
        priority: str = "NORMAL",
        asset: Asset | None = None,
    ) -> ServiceRequest:
        """A request of customer A in org A, inserted directly in `status`."""
        return make_request(
            self.db,
            self.w.org_a,
            self.w.customer_a,
            self.property_a,
            self.category_a,
            status=status,
            title=title,
            priority=priority,
            asset=asset,
        )

    def get(self, path: str, hdrs: dict[str, str], **params: Any) -> Response:
        return self.client.get(f"{API}{path}", headers=hdrs, params=params)

    def post(self, path: str, hdrs: dict[str, str], json: Mapping[str, object]) -> Response:
        return self.client.post(f"{API}{path}", headers=hdrs, json=dict(json))

    def patch(self, path: str, hdrs: dict[str, str], json: Mapping[str, object]) -> Response:
        return self.client.patch(f"{API}{path}", headers=hdrs, json=dict(json))

    def move(self, req_id: object, hdrs: dict[str, str], to: str, **extra: object) -> Response:
        return self.post(f"/requests/{req_id}/transitions", hdrs, {"to_status": to, **extra})

    def upload(
        self,
        req_id: object,
        hdrs: dict[str, str],
        data: bytes,
        *,
        kind: str = "NOTE",
        filename: str = "photo.png",
        content_type: str = "image/png",
        command_id: uuid.UUID | None = None,
    ) -> Response:
        return self.client.post(
            f"{API}/requests/{req_id}/files",
            headers=hdrs,
            files={"file": (filename, data, content_type)},
            data={"kind": kind, "client_command_id": str(command_id or uuid.uuid4())},
        )

    def work_photo(self, req_id: object, hdrs: dict[str, str] | None = None) -> Response:
        """LIFE-05: the assigned technician's photo of the work (needed to complete)."""
        resp = self.upload(req_id, hdrs or self.technician, png("green"), kind="EVIDENCE")
        assert resp.status_code == 201, resp.text
        return resp


def build_env(client: TestClient, db: Session) -> Env:
    w = make_world(db)
    customer2 = make_user(db, "customer2.a@test.local")
    technician2 = make_user(db, "tech2.a@test.local")
    add_member(db, w.org_a, customer2, Role.CUSTOMER)
    add_member(db, w.org_a, technician2, Role.TECHNICIAN)
    property_a = make_property(
        db, w.org_a, w.customer_a, name="Office A", address="1 Erkindik Blvd"
    )
    property_a2 = make_property(
        db, w.org_a, customer2, name="Warehouse A2", address="77 Jibek Jolu St"
    )
    property_b = make_property(db, w.org_b, w.multi, name="Hotel B", address="5 Lake Road")
    return Env(
        client=client,
        db=db,
        w=w,
        customer2_a=customer2,
        technician2_a=technician2,
        tech_a=technician_of(db, w.org_a, w.technician_a),
        tech2_a=technician_of(db, w.org_a, technician2),
        category_a=make_category(db, w.org_a, "Plumbing"),
        property_a=property_a,
        asset_a=make_asset(db, property_a, "AC-001"),
        property_a2=property_a2,
        asset_a2=make_asset(db, property_a2, "BOILER-2"),
        category_b=make_category(db, w.org_b, "Electrical"),
        property_b=property_b,
        asset_b=make_asset(db, property_b, "AC-001"),
    )


@pytest.fixture
def env(client: TestClient, db: Session) -> Env:
    return build_env(client, db)
