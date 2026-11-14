"""Org configuration: working hours, holidays, skills, categories, technician profiles."""

import uuid
from datetime import date, datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, OrgScopedMixin, org_fk, org_unique, uuid_col


class OrgWorkingHours(OrgScopedMixin, Base):
    """One working interval on a weekday (0 = Monday). A day may have several (ORG-02).

    Times are local wall-clock times in the organization's timezone. A weekday without
    rows is a day off.
    """

    __tablename__ = "org_working_hours"

    weekday: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)

    __table_args__ = (
        org_unique(),
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_range"),
        CheckConstraint("end_time > start_time", name="end_after_start"),
        UniqueConstraint("organization_id", "weekday", "start_time"),
    )


class OrgHoliday(OrgScopedMixin, Base):
    """A local date excluded from working time (SLA)."""

    __tablename__ = "org_holidays"

    day: Mapped[date] = mapped_column(Date, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)

    __table_args__ = (org_unique(), UniqueConstraint("organization_id", "day"))


class Skill(OrgScopedMixin, Base):
    __tablename__ = "skills"

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    __table_args__ = (org_unique(), UniqueConstraint("organization_id", "name"))


class ServiceCategory(OrgScopedMixin, Base):
    """ORG-03: name, description, required skills, default duration, active flag."""

    __tablename__ = "service_categories"

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    default_duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    __table_args__ = (
        org_unique(),
        UniqueConstraint("organization_id", "name"),
        CheckConstraint("default_duration_minutes BETWEEN 30 AND 1440", name="duration_range"),
    )


class CategoryRequiredSkill(OrgScopedMixin, Base):
    __tablename__ = "category_required_skills"

    category_id: Mapped[uuid.UUID] = uuid_col(index=True)
    skill_id: Mapped[uuid.UUID] = uuid_col(index=True)

    __table_args__ = (
        org_unique(),
        UniqueConstraint("category_id", "skill_id"),
        org_fk("category_id", "service_categories"),
        org_fk("skill_id", "skills"),
    )


class TechnicianProfile(OrgScopedMixin, Base):
    """Extra data for a membership with role TECHNICIAN. Assignments reference this."""

    __tablename__ = "technician_profiles"

    membership_id: Mapped[uuid.UUID] = uuid_col()
    notes: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    # Inactive technicians get no new assignments (ROLE-05); history stays.
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))

    __table_args__ = (
        org_unique(),
        UniqueConstraint("membership_id"),
        org_fk("membership_id", "organization_memberships"),
    )


class TechnicianSkill(OrgScopedMixin, Base):
    __tablename__ = "technician_skills"

    technician_id: Mapped[uuid.UUID] = uuid_col(index=True)
    skill_id: Mapped[uuid.UUID] = uuid_col(index=True)

    __table_args__ = (
        org_unique(),
        UniqueConstraint("technician_id", "skill_id"),
        org_fk("technician_id", "technician_profiles"),
        org_fk("skill_id", "skills"),
    )


class TechnicianAvailability(OrgScopedMixin, Base):
    """Weekly availability interval of a technician, local time of the org (SCHED-01)."""

    __tablename__ = "technician_availability"

    technician_id: Mapped[uuid.UUID] = uuid_col(index=True)
    weekday: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)

    __table_args__ = (
        org_unique(),
        org_fk("technician_id", "technician_profiles"),
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_range"),
        CheckConstraint("end_time > start_time", name="end_after_start"),
        Index("ix_technician_availability_technician_weekday", "technician_id", "weekday"),
    )


class TechnicianTimeOff(OrgScopedMixin, Base):
    """Vacation / day off: an absolute UTC interval [start_at, end_at)."""

    __tablename__ = "technician_time_off"

    technician_id: Mapped[uuid.UUID] = uuid_col(index=True)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(200), nullable=False, server_default="")

    __table_args__ = (
        org_unique(),
        org_fk("technician_id", "technician_profiles"),
        CheckConstraint("end_at > start_at", name="end_after_start"),
        Index("ix_technician_time_off_technician_start", "technician_id", "start_at"),
    )
