"""Scheduling world for phase 4 tests, on top of `request_env.Env`.

Org A (timezone Asia/Bishkek, UTC+6): category "Plumbing" requires the skill "Pipes".
`tech_a` and `tech2_a` have the skill and work Monday-Friday 09:00-18:00 local time.
`tech3` (no skills) works the same hours. `monday` is a Monday 1-7 days in the future.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from httpx import Response

from app.models import ServiceRequest, Skill, TechnicianProfile, User
from app.models.enums import Role
from tests.factories import (
    add_member,
    give_skills,
    make_skill,
    make_user,
    require_skills,
    set_availability,
    technician_of,
)
from tests.request_env import Env

BISHKEK = ZoneInfo("Asia/Bishkek")


def next_monday() -> date:
    today = datetime.now(BISHKEK).date()
    return today + timedelta(days=7 - today.weekday())


@dataclass
class Sched:
    env: Env
    skill: Skill
    tech3_user: User
    tech3: TechnicianProfile
    monday: date

    def at(self, hhmm: str, day: int = 0) -> datetime:
        """Local time `hhmm` on `monday + day`, as a UTC instant."""
        local = datetime.combine(self.monday + timedelta(days=day), time.fromisoformat(hhmm))
        return local.replace(tzinfo=BISHKEK).astimezone(UTC)

    def slot(self, start: str, end: str, day: int = 0) -> tuple[str, str]:
        return self.at(start, day).isoformat(), self.at(end, day).isoformat()

    def triaged(self, title: str = "Kitchen tap is leaking") -> ServiceRequest:
        return self.env.request("TRIAGED", title=title)

    def assign(
        self,
        req: ServiceRequest,
        tech: TechnicianProfile,
        start: str,
        end: str,
        *,
        day: int = 0,
        hdrs: dict[str, str] | None = None,
    ) -> Response:
        start_at, end_at = self.slot(start, end, day)
        return self.env.post(
            f"/requests/{req.id}/assignment",
            hdrs or self.env.dispatcher,
            {"technician_id": str(tech.id), "start_at": start_at, "end_at": end_at},
        )

    def reschedule(
        self,
        req: ServiceRequest,
        tech: TechnicianProfile,
        start: str,
        end: str,
        *,
        day: int = 0,
        reason: str | None = "Visit moved by the dispatcher",
    ) -> Response:
        """`reason=None` sends no reason at all (the API must refuse it with 422)."""
        start_at, end_at = self.slot(start, end, day)
        body: dict[str, object] = {
            "technician_id": str(tech.id),
            "start_at": start_at,
            "end_at": end_at,
        }
        if reason is not None:
            body["reason"] = reason
        return self.env.post(f"/requests/{req.id}/assignment/reschedule", self.env.dispatcher, body)


def build_sched(env: Env) -> Sched:
    db, org = env.db, env.w.org_a
    skill = make_skill(db, org, "Pipes")
    require_skills(db, env.category_a, skill)
    tech3_user = make_user(db, "tech3.a@test.local")
    add_member(db, org, tech3_user, Role.TECHNICIAN)
    tech3 = technician_of(db, org, tech3_user)
    for tech in (env.tech_a, env.tech2_a):
        give_skills(db, tech, skill)
    for tech in (env.tech_a, env.tech2_a, tech3):
        set_availability(db, tech)
    return Sched(env=env, skill=skill, tech3_user=tech3_user, tech3=tech3, monday=next_monday())


@pytest.fixture
def sched(env: Env) -> Sched:
    return build_sched(env)
