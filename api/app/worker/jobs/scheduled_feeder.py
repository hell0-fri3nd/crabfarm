import asyncio
import logging
from datetime import datetime, timezone

from aio_pika.exceptions import AMQPError

from app.core import settings
from app.devices.feeding import (
    DueRun,
    FeederCommand,
    ScheduleRunServices,
    ScheduleRunStatus,
)
from app.infrastructure.messaging import (
    CRAB_FEEDER_COMMAND,
    RabbitClient,
    send_to_device,
)

logger = logging.getLogger(__name__)


class ScheduledFeeder:
    """Sends each enabled schedule to the feeder at its time, at most once per farm day."""

    def __init__(self, broker: RabbitClient, runs: ScheduleRunServices | None = None):
        self._broker = broker
        self._runs = runs or ScheduleRunServices()
        self._check_seconds = settings.feeding_check_seconds

    async def run(self, stop: asyncio.Event) -> None:
        logger.info("Scheduled feeder started, checking every %s s", self._check_seconds)
        while not stop.is_set():
            for due in await asyncio.to_thread(self._runs.due, datetime.now(timezone.utc)):
                await self.__feed(due)
            try:
                await asyncio.wait_for(stop.wait(), timeout=self._check_seconds)
            except TimeoutError:
                continue

    async def __feed(self, due: DueRun) -> None:
        if (run := await asyncio.to_thread(self._runs.claim, due)) is None:
            return
        if not run.cage_names:
            await asyncio.to_thread(self._runs.finish, run, ScheduleRunStatus.NO_ACTIVE_CAGES)
            logger.info("%s skipped: no active cages", run.schedule_name)
            return

        command = FeederCommand.build(run.cage_names)
        try:
            is_delivered = await send_to_device(self._broker, CRAB_FEEDER_COMMAND, command)
        except (AMQPError, OSError, TimeoutError):
            # Claimed already, so the run is recorded as failed rather than retried: a retry could feed twice
            await asyncio.to_thread(self._runs.finish, run, ScheduleRunStatus.FAILED, command)
            raise
        run_status = ScheduleRunStatus.SENT if is_delivered else ScheduleRunStatus.FEEDER_OFFLINE
        await asyncio.to_thread(self._runs.finish, run, run_status, command)
        logger.info("%s: %s (%s)", run.schedule_name, run_status.value, command)
