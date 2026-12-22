import json
from datetime import datetime, timedelta, timezone

from app.assistant.chat.graph.tools.device_tools import (
    read_device_connections,
    to_device_status,
)
from app.devices.registry import DeviceConnectionChange, DeviceLastSeen
from app.infrastructure.messaging import CRAB_FEEDER_STATUS, CRAB_SCALES
from app.infrastructure.streaming import HubMessage

STARTED = datetime(2026, 12, 22, 0, 0, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 22, 2, 0, tzinfo=timezone.utc)
HEARTBEAT = {"command": "PING", "feeder": "", "status": "ONLINE"}
WEIGHT = {"weight": 554.0, "unit": "grams"}


def message(body: dict, routing_key: str) -> HubMessage:
    return HubMessage(routing_key=routing_key, body=json.dumps(body).encode())


def lines(last_seen, changes) -> list[str]:
    return [str(connection) for connection in read_device_connections(last_seen, changes, now=NOW)]


def test_a_connected_device_says_since_when_it_connected():
    last_seen = DeviceLastSeen(hub=None, started_at=STARTED)
    last_seen.offer(message(HEARTBEAT, CRAB_FEEDER_STATUS), now=NOW - timedelta(seconds=2))
    changes = {"feeder": DeviceConnectionChange(is_connected=True, occurred_at=NOW - timedelta(hours=3))}

    assert "- Feeder: connected since Dec 22, 7:00 AM" in lines(last_seen, changes)


def test_a_device_that_went_quiet_says_when_its_last_message_came():
    last_seen = DeviceLastSeen(hub=None, started_at=STARTED)
    last_seen.offer(message(WEIGHT, CRAB_SCALES), now=NOW - timedelta(minutes=20))
    changes = {"scale": DeviceConnectionChange(is_connected=False, occurred_at=NOW - timedelta(minutes=19))}

    assert "- Crab scale: not connected since Dec 22, 9:40 AM" in lines(last_seen, changes)


def test_a_device_never_heard_from_uses_its_recorded_disconnect():
    last_seen = DeviceLastSeen(hub=None, started_at=STARTED)
    changes = {"water_sensors": DeviceConnectionChange(is_connected=False, occurred_at=NOW - timedelta(days=1))}

    assert lines(last_seen, changes) == [
        "- Crab scale: not connected",
        "- Water sensors: not connected since Dec 21, 10:00 AM",
        "- Feeder: not connected",
    ]


def test_a_recorded_disconnect_is_not_given_as_when_a_live_device_connected():
    last_seen = DeviceLastSeen(hub=None, started_at=STARTED)
    last_seen.offer(message(HEARTBEAT, CRAB_FEEDER_STATUS), now=NOW - timedelta(seconds=2))
    changes = {"feeder": DeviceConnectionChange(is_connected=False, occurred_at=NOW - timedelta(hours=3))}

    assert "- Feeder: connected" in lines(last_seen, changes)


def test_without_live_tracking_the_last_recorded_state_is_given_as_such():
    changes = {
        "scale": DeviceConnectionChange(is_connected=False, occurred_at=NOW - timedelta(hours=1)),
        "feeder": DeviceConnectionChange(is_connected=True, occurred_at=NOW - timedelta(hours=3)),
    }

    connections = read_device_connections(None, changes, now=NOW)
    status = to_device_status(connections, now=NOW)

    assert [str(connection) for connection in connections] == [
        "- Crab scale: not connected when last recorded (Dec 22, 9:00 AM)",
        "- Water sensors: no connection recorded",
        "- Feeder: connected when last recorded (Dec 22, 7:00 AM)",
    ]
    assert "Live device status isn't available right now" in status


def test_a_device_not_heard_from_just_after_startup_is_not_called_disconnected():
    last_seen = DeviceLastSeen(hub=None, started_at=NOW - timedelta(seconds=3))
    changes = {"feeder": DeviceConnectionChange(is_connected=True, occurred_at=NOW - timedelta(hours=3))}

    assert "- Feeder: connected when last recorded (Dec 22, 7:00 AM)" in lines(last_seen, changes)


def test_the_status_names_the_moment_and_every_device():
    last_seen = DeviceLastSeen(hub=None, started_at=STARTED)
    last_seen.offer(message(HEARTBEAT, CRAB_FEEDER_STATUS), now=NOW - timedelta(seconds=2))

    status = to_device_status(read_device_connections(last_seen, {}, now=NOW), now=NOW)

    assert status.startswith("Devices at Dec 22, 10:00 AM.")
    assert status.endswith("- Crab scale: not connected\n- Water sensors: not connected\n- Feeder: connected")
    assert "Live device status isn't available" not in status
