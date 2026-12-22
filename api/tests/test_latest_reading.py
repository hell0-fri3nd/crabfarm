import json
from datetime import timedelta

from app.devices.water_sensors import LatestWaterReading
from app.infrastructure.messaging import CRAB_SCALES, CRAB_SENSORS
from app.infrastructure.streaming import HubMessage

READING = {"temperature": 28.6, "ph": 7.9, "salinity": 18.0, "ammonia": 0.62, "turbidity": 25, "dissolved_oxygen": 5.4}


def message(body: dict, routing_key: str = CRAB_SENSORS) -> HubMessage:
    return HubMessage(routing_key=routing_key, body=json.dumps(body).encode())


def test_keeps_the_newest_valid_reading():
    latest = LatestWaterReading(hub=None)
    latest.offer(message(READING))
    latest.offer(message({**READING, "ammonia": 1.4}))

    assert latest.reading.ammonia_mg_l == 1.4
    assert latest.is_live()


def test_ignores_invalid_bodies_and_other_devices():
    latest = LatestWaterReading(hub=None)
    latest.offer(message(READING))
    latest.offer(message({"temperature": "hot"}))
    latest.offer(message({"weight": 554.0, "unit": "grams"}, routing_key=CRAB_SCALES))

    assert latest.reading.ammonia_mg_l == 0.62


def test_a_reading_older_than_the_live_window_is_not_live():
    latest = LatestWaterReading(hub=None)
    assert not latest.is_live()

    latest.offer(message(READING))

    assert not latest.is_live(now=latest.reading.received_at + timedelta(seconds=11))
