from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from app.assistant.chat.graph.tools.crab_tools import build_forecast_chart, build_logs_chart
from app.assistant.chat.graph.tools.water_tools import (
    SensorNow,
    WaterNow,
    build_history_chart,
    build_water_now_chart,
)
from app.crab_management.logs import Logs, LogType
from app.devices.water_sensors import (
    WaterSensorLogs,
    WaterSensorName,
    WaterSensorStatus,
    WaterSensorThresholdServices,
)

NAMES = {1: "A1", 2: "A2", 3: "A10", 4: "B1"}
THRESHOLDS = WaterSensorThresholdServices().list().details


def log(crab_id: int, day: int, width: str, weight: str, log_type: LogType = LogType.ACTUAL) -> Logs:
    hour = 0 if log_type is LogType.PREDICTION else 4
    return Logs(
        crab_id=crab_id,
        batch_id=2,
        user_id=uuid4(),
        log_type=log_type,
        width_mm=Decimal(width),
        weight_g=Decimal(weight),
        created_at=datetime(2026, 12, day, hour, 0, tzinfo=timezone.utc),
    )


def forecast(crab_id: int, day: int, width: str, weight: str) -> Logs:
    return log(crab_id, day, width, weight, LogType.PREDICTION)


def sensor_log(sensor: WaterSensorName, slot: int, value: str, status: str = "normal") -> WaterSensorLogs:
    at = datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc) + timedelta(minutes=30 * slot)
    return WaterSensorLogs(
        sensor=sensor, value=Decimal(value), status=WaterSensorStatus(status), measured_at=at, slot_at=at
    )


def test_one_crabs_forecast_is_a_weight_and_a_width_line():
    measured = [log(1, 10, "95.00", "300.00"), log(1, 20, "98.10", "322.00")]
    predictions = [forecast(1, 29, "99.50", "330.00"), forecast(1, 28, "99.20", "327.00")]

    table, chart = build_forecast_chart("A1", NAMES, measured, predictions, as_table=False)

    assert (chart["kind"], chart["view"], chart["title"]) == ("series", "chart", "Growth forecast · A1")
    assert [(panel["mark"], panel["title"]) for panel in chart["panels"]] == [
        ("line", "Weight (g)"),
        ("line", "Width (mm)"),
    ]
    assert table.columns == ["Day", "Type", "Width (mm)", "Weight (g)"]
    assert table.rows[0] == ["Dec 10", "Actual", "95", "300"]
    assert table.rows[-1] == ["Dec 29", "Forecast", "99.5", "330"]
    assert chart["table"]["rows"] == table.rows


def test_a_chart_opens_as_a_table_when_the_user_asked_for_one():
    predictions = [forecast(1, 29, "99.50", "330.00")]

    _, chart = build_forecast_chart("A1", NAMES, [], predictions, as_table=True)

    assert chart["view"] == "table"


def test_every_crabs_forecast_is_its_change_from_the_latest_measured_log_in_cage_order():
    measured = [log(1, 10, "95.00", "300.00"), log(1, 20, "98.10", "322.00"), log(2, 21, "101.00", "298.00")]
    predictions = [
        forecast(3, 29, "89.00", "246.00"),
        forecast(2, 29, "101.20", "295.00"),
        forecast(1, 29, "99.50", "330.00"),
        forecast(1, 28, "99.20", "327.00"),
    ]

    table, chart = build_forecast_chart(None, NAMES, measured, predictions, as_table=False)
    weight, width = chart["panels"]

    assert chart["title"] == "Growth forecast · all crabs"
    assert (weight["mark"], weight["title"]) == ("bar", "Forecast weight change (g)")
    assert weight["labels"] == ["A1", "A2", "A10"]
    assert weight["series"][0]["values"] == [8, -3, None]
    assert width["series"][0]["values"] == [1.4, 0.2, None]
    assert table.columns == ["Crab", "Forecast day", "Width (mm)", "Weight (g)", "Latest measured"]
    assert table.rows[0][:4] == ["A1", "Dec 29", "99.5", "330"]
    assert table.rows[2] == ["A10", "Dec 29", "89", "246", "—"]


def test_no_saved_forecast_means_no_chart():
    _, chart = build_forecast_chart(None, NAMES, [log(1, 20, "98.10", "322.00")], [], as_table=False)

    assert chart is None


def test_one_crabs_logs_are_lines_and_the_table_says_what_was_left_out():
    logs = [forecast(1, 29, "99.50", "330.00"), log(1, 20, "98.10", "322.00"), log(1, 10, "95.00", "300.00")]

    table, chart = build_logs_chart("A1", True, NAMES, logs, total=9, log_type=None, as_table=False)

    assert chart["title"] == "Crab logs · A1"
    assert [panel["mark"] for panel in chart["panels"]] == ["line", "line"]
    assert chart["panels"][0]["labels"] == ["Dec 10", "Dec 20", "Dec 29"]
    assert table.columns == ["Crab", "Batch", "Type", "Width (mm)", "Weight (g)", "When"]
    assert table.rows[0][:5] == ["A1", "2", "Forecast", "99.5", "330"]
    assert table.note == "Showing 3 of 9 logs"


def test_many_crabs_logs_are_bars_of_each_crabs_newest_measured_log():
    logs = [
        forecast(1, 29, "99.50", "330.00"),
        log(2, 21, "101.00", "298.00"),
        log(1, 20, "98.10", "322.00"),
        log(1, 10, "95.00", "300.00"),
    ]

    _, chart = build_logs_chart("batch 2", False, NAMES, logs, total=4, log_type=None, as_table=False)
    weight, width = chart["panels"]

    assert chart["title"] == "Crab logs · batch 2"
    assert (weight["mark"], weight["title"]) == ("bar", "Latest weight (g)")
    assert weight["labels"] == ["A1", "A2"]
    assert weight["series"][0]["values"] == [322, 298]
    assert width["title"] == "Latest width (mm)"


def test_forecast_logs_of_many_crabs_are_titled_as_forecast():
    logs = [forecast(2, 29, "101.20", "295.00"), forecast(1, 29, "99.50", "330.00"), forecast(1, 28, "99.20", "327.00")]

    _, chart = build_logs_chart("all crabs", False, NAMES, logs, total=3, log_type="prediction", as_table=False)

    assert chart["panels"][0]["title"] == "Forecast weight (g)"
    assert chart["panels"][0]["series"][0]["values"] == [330, 295]


def test_no_logs_means_no_chart():
    _, chart = build_logs_chart("all crabs", False, NAMES, [], total=0, log_type=None, as_table=False)

    assert chart is None


def test_water_history_is_a_line_per_sensor_and_one_table_row_per_reading_time():
    logs = [
        sensor_log(WaterSensorName.AMMONIA, 2, "0.620"),
        sensor_log(WaterSensorName.PH, 2, "8.000"),
        sensor_log(WaterSensorName.AMMONIA, 1, "1.200", "warning"),
        sensor_log(WaterSensorName.PH, 1, "8.100"),
        sensor_log(WaterSensorName.AMMONIA, 0, "0.400"),
    ]

    table, chart = build_history_chart(None, 24, logs, as_table=False)

    assert chart["title"] == "Water · last 24 h"
    assert [panel["title"] for panel in chart["panels"]] == ["pH", "Ammonia (mg/L)"]
    assert chart["panels"][1]["series"][0]["values"] == [0.4, 1.2, 0.62]
    assert chart["panels"][1]["statuses"] == ["normal", "warning", "normal"]
    assert table.columns == ["When", "pH", "Ammonia (mg/L)"]
    assert table.rows == [
        ["Dec 20, 9:00 AM", "8", "0.62"],
        ["Dec 20, 8:30 AM", "8.1", "1.2 (warning)"],
        ["Dec 20, 8:00 AM", "—", "0.4"],
    ]


def test_one_sensors_history_is_named_after_it():
    _, chart = build_history_chart(WaterSensorName.AMMONIA, 48, [sensor_log(WaterSensorName.AMMONIA, 0, "0.400")], False)

    assert chart["title"] == "Ammonia · last 48 h"


def test_no_saved_readings_mean_no_chart():
    _, chart = build_history_chart(None, 24, [], as_table=False)

    assert chart is None


def test_the_water_now_is_a_meter_per_sensor_with_its_bands():
    water = WaterNow(
        is_live=True,
        measured_at=datetime(2026, 12, 22, 2, 0, tzinfo=timezone.utc),
        sensors=(SensorNow(WaterSensorName.OXYGEN, 4.4, "danger"), SensorNow(WaterSensorName.PH, 8.0, "normal")),
    )

    chart = build_water_now_chart(water, THRESHOLDS, as_table=False)
    oxygen = chart["meters"][0]

    assert (chart["kind"], chart["title"]) == ("meters", "Water now")
    assert [meter["sensor"] for meter in chart["meters"]] == ["oxygen", "ph"]
    assert (oxygen["value"], oxygen["status"]) == (4.4, "danger")
    assert oxygen["danger"] and "normal_range" in oxygen
    assert chart["table"]["columns"] == ["Sensor", "Value", "Status", "Normal range"]
    assert chart["table"]["rows"][0][:3] == ["Oxygen", "4.4 mg/L", "Danger"]


def test_a_saved_reading_is_titled_with_its_time():
    water = WaterNow(
        is_live=False,
        measured_at=datetime(2026, 12, 22, 1, 30, tzinfo=timezone.utc),
        sensors=(SensorNow(WaterSensorName.PH, 8.0, "normal"),),
    )

    assert build_water_now_chart(water, THRESHOLDS, as_table=False)["title"] == "Water · saved Dec 22, 9:30 AM"


def test_silent_sensors_mean_no_chart():
    water = WaterNow(is_live=False, measured_at=None, sensors=())

    assert build_water_now_chart(water, THRESHOLDS, as_table=False) is None


def test_a_farm_forecast_without_measured_logs_plots_the_forecast_itself():
    predictions = [forecast(2, 29, "101.20", "295.00"), forecast(1, 29, "99.50", "330.00")]

    table, chart = build_forecast_chart(None, NAMES, [], predictions, as_table=True)

    assert chart["view"] == "table"
    assert chart["panels"][0]["title"] == "Forecast weight (g)"
    assert chart["panels"][0]["series"][0]["values"] == [330, 295]
    assert len(table.rows) == 2


def test_many_crabs_bars_use_every_measured_log_not_only_the_listed_page():
    page = [forecast(2, 29, "101.20", "295.00"), forecast(1, 29, "99.50", "330.00")]
    measured = [log(1, 10, "95.00", "300.00"), log(1, 20, "98.10", "322.00"), log(2, 21, "101.00", "298.00")]

    table, chart = build_logs_chart(
        "all crabs", False, NAMES, page, total=350, log_type=None, as_table=False, measured=measured
    )

    assert chart["panels"][0]["title"] == "Latest weight (g)"
    assert chart["panels"][0]["labels"] == ["A1", "A2"]
    assert chart["panels"][0]["series"][0]["values"] == [322, 298]
    assert table.note == "Showing 2 of 350 logs"


def test_a_history_that_was_cut_short_is_titled_with_what_it_covers():
    logs = [sensor_log(WaterSensorName.AMMONIA, 1, "0.620"), sensor_log(WaterSensorName.AMMONIA, 0, "0.400")]

    _, chart = build_history_chart(None, 168, logs, as_table=False, is_cut=True)

    assert chart["title"] == "Water · since Dec 20, 8:00 AM"
