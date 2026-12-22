from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.exc import OperationalError

from app.assistant.chat.graph import FarmSnapshot, FarmSnapshots, SnapshotError
from app.assistant.chat.graph.tools import snapshot_tools
from app.assistant.chat.graph.tools.crab_tools import to_last_forecast_days
from app.assistant.chat.graph.tools.snapshot_tools import (
    to_crab_growth,
    to_growth_highlights,
    to_unmeasured,
    to_water_highlights,
)
from app.assistant.chat.graph.tools.water_tools import SensorNow, WaterNow
from app.core import AuthUser, Role, settings
from app.crab_management.logs import Logs, LogType
from app.devices.water_sensors import WaterSensorName

NAMES = {1: "A1", 2: "A2", 3: "A10", 4: "B1"}


def log(crab_id: int, day: int, width: str, weight: str, log_type: LogType = LogType.ACTUAL) -> Logs:
    return Logs(
        crab_id=crab_id,
        batch_id=2,
        user_id=uuid4(),
        log_type=log_type,
        width_mm=Decimal(width),
        weight_g=Decimal(weight),
        created_at=datetime(2026, 12, day, 4, 0, tzinfo=timezone.utc),
    )


def measured() -> list[Logs]:
    return [
        log(1, 10, "95.00", "300.00"),
        log(1, 20, "98.10", "322.00"),
        log(2, 10, "101.40", "310.00"),
        log(2, 21, "101.00", "298.00"),
        log(3, 19, "88.00", "240.00"),
    ]


def test_each_crab_gets_one_line_in_cage_order():
    forecast = {1: log(1, 29, "99.50", "330.00", LogType.PREDICTION)}

    crabs = to_crab_growth(NAMES, measured(), forecast)

    assert [crab.name for crab in crabs] == ["A1", "A2", "A10"]
    assert str(crabs[0]) == (
        "- A1 (batch 2): 98.1 mm, 322 g on Dec 20; +3.1 mm, +22 g since Dec 10 (2 logged days); "
        "forecast for Dec 29: 99.5 mm, 330 g"
    )
    assert str(crabs[2]) == "- A10 (batch 2): 88 mm, 240 g on Dec 19; only one logged day in the period"
    assert to_unmeasured(NAMES, crabs) == ["B1"]


def test_growth_highlights_name_lost_weight_missing_logs_and_a_missing_forecast():
    crabs = to_crab_growth(NAMES, measured(), {})

    highlights = to_growth_highlights(crabs, ["B1"], None, has_forecast=False, model_state="due", days=14)

    assert highlights == [
        "A2 lost 12 g since Dec 10 (310 g to 298 g).",
        "1 crab has no measured log in the last 14 days: B1.",
        "No growth forecast is saved for the coming days.",
        "The growth model is due for retraining.",
    ]


def test_with_no_recent_logs_the_highlight_says_when_the_last_one_was():
    last = log(1, 2, "95.00", "300.00")

    highlights = to_growth_highlights([], ["A1"], last, has_forecast=True, model_state="ready", days=14)

    assert highlights == ["No crab has a measured log in the last 14 days. The last one is from Dec 2."]


def test_water_highlights_cover_quiet_sensors_and_readings_outside_normal():
    water = WaterNow(
        is_live=False,
        measured_at=datetime(2026, 12, 22, 2, 0, tzinfo=timezone.utc),
        sensors=(
            SensorNow(WaterSensorName.OXYGEN, 4.4, "danger"),
            SensorNow(WaterSensorName.PH, 8.0, "normal"),
        ),
    )

    highlights = to_water_highlights(water)

    assert highlights[0].startswith("The water sensors aren't sending live readings; the last saved reading is from Dec 22")
    assert highlights[1].startswith("oxygen is 4.4 mg/L (danger; normal ")
    assert len(highlights) == 2


def test_the_last_forecast_day_is_the_first_seen_when_newest_first():
    later = log(1, 29, "99.50", "330.00", LogType.PREDICTION)
    earlier = log(1, 28, "99.20", "327.00", LogType.PREDICTION)

    assert to_last_forecast_days([later, earlier]) == {1: later}


def test_a_snapshot_with_no_highlights_says_nothing_stands_out():
    snapshot = FarmSnapshot(built_at=datetime.now(timezone.utc), water="w", growth="g", highlights=())

    assert snapshot.standing_out.startswith("- Nothing stands out")
    assert "Water\nw" in str(snapshot) and "Crab logs and forecast\ng" in str(snapshot)


def actor() -> AuthUser:
    return AuthUser(id=uuid4(), role=Role.STAFF, expires_at=datetime.now(timezone.utc) + timedelta(minutes=15))


def test_one_snapshot_is_reused_until_it_is_too_old(monkeypatch):
    built = []

    def build(actor, latest_water) -> FarmSnapshot:
        built.append(actor)
        return FarmSnapshot(built_at=datetime(2026, 12, 22, 2, 0, tzinfo=timezone.utc), water="w", growth="g", highlights=())

    monkeypatch.setattr(snapshot_tools, "build_farm_snapshot", build)
    snapshots = FarmSnapshots()
    start = datetime(2026, 12, 22, 2, 0, tzinfo=timezone.utc)
    age = timedelta(seconds=settings.assistant_snapshot_seconds)

    first = snapshots.get(actor(), now=start)
    assert snapshots.get(actor(), now=start + age - timedelta(seconds=1)) is first
    snapshots.get(actor(), now=start + age)

    assert len(built) == 2


def test_a_database_failure_becomes_a_snapshot_error(monkeypatch):
    def build(actor, latest_water):
        raise OperationalError("select 1", {}, Exception("connection refused"))

    monkeypatch.setattr(snapshot_tools, "build_farm_snapshot", build)

    with pytest.raises(SnapshotError):
        FarmSnapshots().get(actor())
