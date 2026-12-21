from datetime import date, datetime
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import (
    Column,
    DateTime,
    Enum as SAEnum,
    UniqueConstraint,
)
from sqlmodel import Field, func

from app.core import Base

SCHEMA = "devices"


class ScheduleRunStatus(str, Enum):
    SENDING         = "sending"
    SENT            = "sent"
    FEEDER_OFFLINE  = "feeder_offline"
    NO_ACTIVE_CAGES = "no_active_cages"
    FAILED          = "failed"


class ScheduleRuns(Base, table=True):
    """One schedule's run on one farm day. The unique pair is claimed before the feeder is called, so a run never repeats."""

    __tablename__ = "schedule_runs"
    __table_args__ = (
        UniqueConstraint("schedule_id", "run_date"),
        {"schema": SCHEMA},
    )

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    schedule_id: UUID = Field(foreign_key="devices.schedules.id", ondelete="CASCADE", index=True)
    run_date: date
    status: ScheduleRunStatus = Field(
        default=ScheduleRunStatus.SENDING,
        sa_column=Column(
            SAEnum(
                ScheduleRunStatus,
                name="schedule_run_status",
                schema=SCHEMA,
                values_callable=lambda e: [m.value for m in e],
            ),
            nullable=False,
        ),
    )
    command: str | None = Field(default=None, max_length=120)

    created_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=False, server_default=func.now()),
    )
    updated_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()),
    )
