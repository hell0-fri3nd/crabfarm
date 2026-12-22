import asyncio
import logging
from datetime import datetime, timezone

from app.infrastructure.messaging import CRAB_SENSORS
from app.infrastructure.streaming import HubMessage, StreamHub
from ..schemas import WaterSensorReadingEvent
from .stream_services import WaterSensorStreamServices

logger = logging.getLogger(__name__)

# The same window the web uses before it calls a device disconnected
LIVE_WINDOW_SECONDS = 10


class LatestWaterReading:
    """The newest live reading, kept in memory for callers that can't wait on the stream (the assistant).
    The 30-minute logs stay the only stored history."""

    def __init__(self, hub: StreamHub):
        self.hub = hub
        self._reading: WaterSensorReadingEvent | None = None
        self._task: asyncio.Task[None] | None = None

    @property
    def reading(self) -> WaterSensorReadingEvent | None:
        return self._reading

    def is_live(self, now: datetime | None = None) -> bool:
        if self._reading is None:
            return False
        now = now or datetime.now(timezone.utc)
        return (now - self._reading.received_at).total_seconds() <= LIVE_WINDOW_SECONDS

    def offer(self, message: HubMessage) -> None:
        if reading := WaterSensorStreamServices.to_reading(message):
            self._reading = reading

    async def __run(self) -> None:
        async with self.hub.subscribe(CRAB_SENSORS) as queue:
            while True:
                self.offer(await queue.get())

    def start(self) -> None:
        self._task = asyncio.create_task(self.__run(), name="latest-water-reading")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None

    def __repr__(self) -> str:
        return f"LatestWaterReading(has_reading={self._reading is not None}, live={self.is_live()})"
