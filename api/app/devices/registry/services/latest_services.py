import asyncio
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError

from app.devices.water_sensors import LIVE_WINDOW_SECONDS
from app.infrastructure.streaming import HubMessage, StreamHub
from ..schemas import DeviceName
from .stream_services import DEVICES

LIVE_WINDOW = timedelta(seconds=LIVE_WINDOW_SECONDS)


class DeviceLastSeen:
    """When each device last sent a valid message, kept in memory for callers that can't wait on the stream
    (the assistant). Connected means the same as on the web: a message within the live window."""

    def __init__(self, hub: StreamHub, started_at: datetime | None = None):
        self.hub = hub
        self._started_at = started_at or datetime.now(timezone.utc)
        self._seen_at: dict[DeviceName, datetime] = {}
        self._task: asyncio.Task[None] | None = None

    def seen_at(self, device: DeviceName) -> datetime | None:
        return self._seen_at.get(device)

    def is_connected(self, device: DeviceName, now: datetime | None = None) -> bool:
        seen_at = self._seen_at.get(device)
        return seen_at is not None and (now or datetime.now(timezone.utc)) - seen_at <= LIVE_WINDOW

    def knows(self, device: DeviceName, now: datetime | None = None) -> bool:
        """Until a full live window has passed since it started listening, silence doesn't mean disconnected."""
        return device in self._seen_at or (now or datetime.now(timezone.utc)) - self._started_at >= LIVE_WINDOW

    def offer(self, message: HubMessage, now: datetime | None = None) -> None:
        if message.routing_key not in DEVICES:
            return
        device, message_schema = DEVICES[message.routing_key]
        try:
            message_schema.model_validate_json(message.body)
        except ValidationError:
            return
        self._seen_at[device] = now or datetime.now(timezone.utc)

    async def __run(self) -> None:
        async with self.hub.subscribe(*DEVICES) as queue:
            while True:
                self.offer(await queue.get())

    def start(self) -> None:
        self._task = asyncio.create_task(self.__run(), name="device-last-seen")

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
        return f"DeviceLastSeen(seen={sorted(self._seen_at)})"
