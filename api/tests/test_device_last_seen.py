import json
from datetime import datetime, timedelta, timezone

from app.devices.registry import DeviceLastSeen
from app.infrastructure.messaging import (
    CRAB_FEEDER_STATUS,
    CRAB_SCALES,
    CRAB_SENSORS,
)
from app.infrastructure.streaming import HubMessage

STARTED = datetime(2026, 12, 22, 2, 0, tzinfo=timezone.utc)
HEARTBEAT = {"command": "PING", "feeder": "", "status": "ONLINE"}
WEIGHT = {"weight": 554.0, "unit": "grams"}


def message(body: dict, routing_key: str) -> HubMessage:
    return HubMessage(routing_key=routing_key, body=json.dumps(body).encode())


def test_a_device_is_connected_right_after_a_valid_message():
    last_seen = DeviceLastSeen(hub=None, started_at=STARTED)

    last_seen.offer(message(HEARTBEAT, CRAB_FEEDER_STATUS), now=STARTED)

    assert last_seen.is_connected("feeder", now=STARTED + timedelta(seconds=9))
    assert not last_seen.is_connected("scale", now=STARTED + timedelta(seconds=9))


def test_silence_longer_than_the_live_window_is_not_connected():
    last_seen = DeviceLastSeen(hub=None, started_at=STARTED)

    last_seen.offer(message(WEIGHT, CRAB_SCALES), now=STARTED)

    assert not last_seen.is_connected("scale", now=STARTED + timedelta(seconds=11))
    assert last_seen.seen_at("scale") == STARTED


def test_invalid_bodies_and_unknown_topics_do_not_count():
    last_seen = DeviceLastSeen(hub=None, started_at=STARTED)

    last_seen.offer(message({"temperature": "hot"}, CRAB_SENSORS), now=STARTED)
    last_seen.offer(message(WEIGHT, "system.test"), now=STARTED)

    assert last_seen.seen_at("water_sensors") is None
    assert last_seen.seen_at("scale") is None


def test_silence_proves_nothing_until_a_full_window_has_passed():
    last_seen = DeviceLastSeen(hub=None, started_at=STARTED)
    last_seen.offer(message(HEARTBEAT, CRAB_FEEDER_STATUS), now=STARTED + timedelta(seconds=1))

    assert last_seen.knows("feeder", now=STARTED + timedelta(seconds=2))
    assert not last_seen.knows("scale", now=STARTED + timedelta(seconds=2))
    assert last_seen.knows("scale", now=STARTED + timedelta(seconds=10))
