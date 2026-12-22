import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from sqlalchemy.exc import SQLAlchemyError

from app.devices.registry import (
    DEVICE_AUDITS,
    DeviceConnectionChange,
    DeviceLastSeen,
    DeviceName,
    DevicePresenceServices,
)
from app.devices.water_sensors import LIVE_WINDOW_SECONDS
from .shared import to_farm_time

logger = logging.getLogger(__name__)

NOT_LIVE = (
    "Live device status isn't available right now. A line that says \"when last recorded\" is that device's "
    "last connection change saved in Activity, so say it may be out of date."
)
UNREADABLE = "The device status couldn't be read right now."


@dataclass(slots=True, frozen=True)
class DeviceConnection:
    """One device as the assistant may describe it: live, or its last recorded connection change."""

    label: str
    is_connected: bool | None
    is_live: bool
    since: datetime | None

    def __str__(self) -> str:
        if self.is_connected is None:
            return f"- {self.label}: no connection recorded"

        state = "connected" if self.is_connected else "not connected"
        if not self.is_live:
            return f"- {self.label}: {state} when last recorded ({to_farm_time(self.since)})"
        return f"- {self.label}: {state} since {to_farm_time(self.since)}" if self.since else f"- {self.label}: {state}"


def __to_connection(
    device: DeviceName,
    label: str,
    last_seen: DeviceLastSeen | None,
    change: DeviceConnectionChange | None,
    now: datetime,
) -> DeviceConnection:
    if last_seen is None or not last_seen.knows(device, now):
        return DeviceConnection(
            label,
            is_connected=change.is_connected if change else None,
            is_live=False,
            since=change.occurred_at if change else None,
        )

    if last_seen.is_connected(device, now):
        connected_at = change.occurred_at if change and change.is_connected else None
        return DeviceConnection(label, is_connected=True, is_live=True, since=connected_at)

    disconnected_at = change.occurred_at if change and not change.is_connected else None
    return DeviceConnection(
        label, is_connected=False, is_live=True, since=last_seen.seen_at(device) or disconnected_at
    )


def read_device_connections(
    last_seen: DeviceLastSeen | None,
    changes: Mapping[DeviceName, DeviceConnectionChange],
    now: datetime | None = None,
) -> list[DeviceConnection]:
    now = now or datetime.now(timezone.utc)
    return [
        __to_connection(device, audit.label, last_seen, changes.get(device), now)
        for device, audit in DEVICE_AUDITS.items()
    ]


def to_device_status(connections: Sequence[DeviceConnection], now: datetime | None = None) -> str:
    lines = [
        f"Devices at {to_farm_time(now or datetime.now(timezone.utc))}. A device is connected while it keeps "
        f"sending messages; {LIVE_WINDOW_SECONDS} seconds of silence means not connected.",
        *(str(connection) for connection in connections),
    ]
    if not all(connection.is_live for connection in connections):
        lines.insert(1, NOT_LIVE)
    return "\n".join(lines)


@tool
def get_device_status(config: RunnableConfig) -> str:
    """Which devices are connected right now: the crab scale, the water sensors and the feeder, each with when it
    connected or when it went quiet. Use it for any question about a device being connected, offline or disconnected."""
    last_seen = config["configurable"].get("device_last_seen")
    try:
        changes = DevicePresenceServices().last_changes()
    except SQLAlchemyError:
        logger.exception("Reading the devices' last connection changes failed")
        if last_seen is None:
            return UNREADABLE
        changes = {}
    return to_device_status(read_device_connections(last_seen, changes))
