from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy.dialects.postgresql import insert
from sqlmodel import col, select

from app.core import settings
from app.core.audit import (
    ActorType,
    AuditServices,
    Outcome,
    Severity,
)
from app.core.database import SessionFactory
from ..models import (
    Cages,
    ScheduleGroups,
    ScheduleRuns,
    ScheduleRunStatus,
    Schedules,
)
from .feeder_command import FeederCommand
from .summary_services import SCHEDULE_WEEKDAYS


@dataclass(slots=True, frozen=True)
class DueRun:
    schedule_id: UUID
    schedule_name: str
    run_date: date


@dataclass(slots=True, frozen=True)
class ClaimedRun:
    id: UUID
    schedule_id: UUID
    schedule_name: str
    cage_names: list[str]


RUN_AUDITS: dict[ScheduleRunStatus, tuple[Outcome, Severity]] = {
    ScheduleRunStatus.SENT:            (Outcome.SUCCESS, Severity.INFO),
    ScheduleRunStatus.NO_ACTIVE_CAGES: (Outcome.SUCCESS, Severity.INFO),
    ScheduleRunStatus.FEEDER_OFFLINE:  (Outcome.FAILURE, Severity.WARNING),
    ScheduleRunStatus.FAILED:          (Outcome.ERROR,   Severity.ERROR),
}


class ScheduleRunServices:
    """The worker's side of schedules: which runs are due, claiming one, and recording how it went."""

    def __init__(self, audit: AuditServices | None = None, session_factory=SessionFactory):
        self.audit = audit or AuditServices(service="worker")
        self.session_factory = session_factory
        self.time_zone = ZoneInfo(settings.farm_time_zone)
        self.grace = timedelta(minutes=settings.feeding_run_grace_minutes)

    def __is_due(self, schedule: Schedules, farm_now: datetime) -> bool:
        run_at = datetime.combine(farm_now.date(), schedule.feed_time, self.time_zone)
        return farm_now.weekday() in SCHEDULE_WEEKDAYS[schedule.days] and run_at <= farm_now < run_at + self.grace

    def due(self, now: datetime) -> list[DueRun]:
        farm_now = now.astimezone(self.time_zone)
        today = farm_now.date()
        with self.session_factory() as db:
            claimed = set(db.exec(select(ScheduleRuns.schedule_id).where(ScheduleRuns.run_date == today)).all())
            schedules = db.exec(
                select(Schedules).where(col(Schedules.is_enabled), col(Schedules.deleted_at).is_(None))
            ).all()
        return [
            DueRun(schedule.id, schedule.name, today)
            for schedule in schedules
            if schedule.id not in claimed and self.__is_due(schedule, farm_now)
        ]

    def claim(self, run: DueRun) -> ClaimedRun | None:
        """Claims the run and returns the active cages to feed; None when it was already claimed."""
        with self.session_factory() as db:
            run_id = db.exec(
                insert(ScheduleRuns)
                .values(
                    id=uuid4(),
                    schedule_id=run.schedule_id,
                    run_date=run.run_date,
                    status=ScheduleRunStatus.SENDING,
                )
                .on_conflict_do_nothing(index_elements=["schedule_id", "run_date"])
                .returning(ScheduleRuns.id)
            ).first()
            if run_id is None:
                db.rollback()
                return None
            cage_names = db.exec(
                select(Cages.cage_name)
                .join(ScheduleGroups, col(ScheduleGroups.group_code) == col(Cages.group_code))
                .where(ScheduleGroups.schedule_id == run.schedule_id, col(Cages.is_active))
            ).all()
            db.commit()
        feedable = sorted(name for name in cage_names if FeederCommand.is_on_feeder(name))
        return ClaimedRun(run_id[0], run.schedule_id, run.schedule_name, feedable)

    def finish(self, run: ClaimedRun, run_status: ScheduleRunStatus, command: str | None = None) -> None:
        with self.session_factory() as db:
            if row := db.get(ScheduleRuns, run.id):
                row.status, row.command = run_status, command
                db.commit()

        outcome, severity = RUN_AUDITS[run_status]
        self.audit.record(
            action="schedule.run",
            outcome=outcome,
            severity=severity,
            actor_type=ActorType.SYSTEM,
            target_type="schedule",
            target_id=run.schedule_id,
            target_label=run.schedule_name,
            reason=None if outcome is Outcome.SUCCESS else run_status.value.upper(),
            changes={"status": run_status.value, "command": command, "cage_names": run.cage_names},
        )
