from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.assistant.chat.graph.charts import (
    MAX_POINTS,
    build_chart,
    build_crab_bar_panels,
    build_growth_panels,
    build_sensor_panel,
    build_table,
)
from app.assistant.chat.schemas import (
    ChartEvent,
    ChartPanel,
    ChartSeries,
    ChartTable,
)
from app.crab_management.logs import Logs, LogType
from app.devices.water_sensors import (
    WaterSensorLogs,
    WaterSensorName,
    WaterSensorStatus,
)

ZONE = ZoneInfo("Asia/Manila")
TABLE = ChartTable(columns=["Day"], rows=[["Dec 20"]])


def log(day: int, width: str | None, weight: str | None, log_type: LogType = LogType.ACTUAL, hour: int = 4) -> Logs:
    return Logs(
        crab_id=1,
        batch_id=2,
        user_id=uuid4(),
        log_type=log_type,
        width_mm=None if width is None else Decimal(width),
        weight_g=None if weight is None else Decimal(weight),
        created_at=datetime(2026, 12, day, hour, 0, tzinfo=timezone.utc),
    )


def forecast(day: int, width: str, weight: str) -> Logs:
    return log(day, width, weight, LogType.PREDICTION, hour=0)


def sensor_log(index: int, value: str, status: WaterSensorStatus = WaterSensorStatus.NORMAL) -> WaterSensorLogs:
    at = datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc) + timedelta(minutes=30 * index)
    return WaterSensorLogs(
        sensor=WaterSensorName.AMMONIA, value=Decimal(value), status=status, measured_at=at, slot_at=at
    )


def test_growth_panels_put_actual_and_forecast_on_one_day_axis():
    actual = [log(10, "95.00", "300.00"), log(20, "98.10", "322.00")]
    coming = [forecast(28, "99.20", "327.00"), forecast(29, "99.50", "330.00")]

    weight, width = build_growth_panels(actual, coming, ZONE)

    assert (weight.mark, weight.title, weight.unit) == ("line", "Weight (g)", "g")
    assert weight.labels == ["Dec 10", "Dec 20", "Dec 28", "Dec 29"]
    assert [(series.name, series.style) for series in weight.series] == [("Actual", "solid"), ("Forecast", "dashed")]
    assert weight.series[0].values == [300, 322, None, None]
    assert weight.series[1].values == [None, None, 327, 330]
    assert weight.summary == "Latest 322 g on Dec 20. Forecast 330 g by Dec 29 (+8 g)."
    assert (width.title, width.unit) == ("Width (mm)", "mm")
    assert width.summary == "Latest 98.1 mm on Dec 20. Forecast 99.5 mm by Dec 29 (+1.4 mm)."


def test_growth_panels_without_a_forecast_give_the_change_over_the_period():
    weight, _ = build_growth_panels([log(10, "95.00", "300.00"), log(20, "98.10", "322.00")], [], ZONE)

    assert [series.name for series in weight.series] == ["Actual"]
    assert weight.summary == "Latest 322 g on Dec 20 (+22 g since Dec 10)."


def test_the_latest_log_of_a_day_is_that_days_point():
    weight, _ = build_growth_panels([log(20, "98.00", "320.00", hour=1), log(20, "98.10", "322.00", hour=5)], [], ZONE)

    assert weight.labels == ["Dec 20"]
    assert weight.series[0].values == [322]
    assert weight.summary == "Latest 322 g on Dec 20."


def test_a_log_without_a_measure_is_a_gap_not_zero():
    actual = [log(10, "95.00", "300.00"), log(15, "96.00", None), log(20, "98.10", "322.00")]
    coming = [forecast(15, "96.50", "310.00")]

    weight, width = build_growth_panels(actual, coming, ZONE)

    assert weight.labels == ["Dec 10", "Dec 15", "Dec 20"]
    assert weight.series[0].values == [300, None, 322]
    assert width.series[0].values == [95, 96, 98.1]


def test_growth_panels_are_empty_without_logs():
    assert build_growth_panels([], [], ZONE) == []


def test_a_measure_nobody_logged_has_no_panel():
    panels = build_growth_panels([log(10, "95.00", None), log(20, "98.10", None)], [], ZONE)

    assert [panel.title for panel in panels] == ["Width (mm)"]


def test_bar_panels_name_the_highest_and_lowest_crab():
    weight, width = build_crab_bar_panels(
        ["A1", "A2", "A10"], [300, 322, None], [95, None, 88], "Latest weight (g)", "Latest width (mm)"
    )

    assert (weight.mark, weight.unit, weight.labels) == ("bar", "g", ["A1", "A2", "A10"])
    assert weight.series[0].values == [300, 322, None]
    assert weight.summary == "A2 is highest at 322 g, A1 lowest at 300 g."
    assert width.summary == "A1 is highest at 95 mm, A10 lowest at 88 mm."


def test_bar_panels_sign_a_change():
    weight, _ = build_crab_bar_panels(
        ["A1", "A2"], [8, -3.5], [1, 1], "Forecast weight change (g)", "Forecast width change (mm)", is_change=True
    )

    assert weight.summary == "A1 is highest at +8 g, A2 lowest at -3.5 g."


def test_bar_panels_skip_a_measure_nobody_has():
    panels = build_crab_bar_panels(["A1", "A2"], [300, 322], [None, None], "Latest weight (g)", "Latest width (mm)")

    assert [panel.title for panel in panels] == ["Latest weight (g)"]
    assert build_crab_bar_panels([], [], [], "Latest weight (g)", "Latest width (mm)") == []


def test_a_sensor_panel_plots_readings_oldest_first_with_its_normal_band():
    logs = [sensor_log(0, "0.400"), sensor_log(1, "1.200", WaterSensorStatus.WARNING), sensor_log(2, "0.620")]

    panel = build_sensor_panel(WaterSensorName.AMMONIA, logs, ZONE)

    assert (panel.mark, panel.title, panel.unit) == ("line", "Ammonia (mg/L)", "mg/L")
    assert panel.labels == ["8:00 AM", "8:30 AM", "9:00 AM"]
    assert panel.series[0].values == [0.4, 1.2, 0.62]
    assert panel.statuses == ["normal", "warning", "normal"]
    assert panel.band is not None
    assert panel.summary.startswith("Latest 0.62 mg/L. Min 0.4, max 1.2. 1 of 3 readings outside normal (")
    assert panel.summary.endswith("Since Dec 20, 8:00 AM.")


def test_a_long_sensor_range_is_thinned_and_keeps_the_worst_status():
    logs = [sensor_log(index, "0.500") for index in range(200)]
    logs[57] = sensor_log(57, "2.500", WaterSensorStatus.DANGER)

    panel = build_sensor_panel(WaterSensorName.AMMONIA, logs, ZONE)

    assert len(panel.labels) <= MAX_POINTS
    assert len(panel.series[0].values) == len(panel.labels) == len(panel.statuses)
    assert panel.statuses.count("danger") == 1
    assert panel.labels[0] == "Dec 20, 8:00 AM"
    assert "1 of 200 readings outside normal" in panel.summary


def test_a_sensor_panel_without_logs_is_none():
    assert build_sensor_panel(WaterSensorName.PH, [], ZONE) is None


def test_the_table_note_says_when_rows_were_left_out():
    rows = [["A1", "322"], ["A2", "298"]]

    assert build_table(["Crab", "Weight (g)"], rows, total=5, noun="logs").note == "Showing 2 of 5 logs"
    assert build_table(["Crab", "Weight (g)"], rows, total=2, noun="logs").note is None
    assert build_table(["Crab", "Weight (g)"], rows).note is None


def test_a_chart_needs_panels_or_meters():
    assert build_chart("Crab logs · A1", TABLE, as_table=False) is None
    assert build_chart("Crab logs · A1", TABLE, as_table=False, panels=[]) is None


def test_a_chart_opens_as_a_table_only_when_asked():
    panels = build_growth_panels([log(10, "95.00", "300.00")], [], ZONE)

    chart = build_chart("Crab logs · A1", TABLE, as_table=False, panels=panels)
    as_table = build_chart("Crab logs · A1", TABLE, as_table=True, panels=panels)

    assert (chart["kind"], chart["view"], chart["title"]) == ("series", "chart", "Crab logs · A1")
    assert as_table["view"] == "table"
    assert ChartEvent.model_validate(chart).table == TABLE


def test_chart_panel_rejects_a_series_longer_than_its_labels():
    with pytest.raises(ValidationError):
        ChartPanel(
            mark="line",
            title="Weight (g)",
            summary="",
            labels=["Dec 20"],
            series=[ChartSeries(name="Actual", values=[300, 322])],
        )


def test_chart_event_rejects_a_kind_without_its_data():
    with pytest.raises(ValidationError):
        ChartEvent(kind="series", title="Crab logs", table=TABLE)
    with pytest.raises(ValidationError):
        ChartEvent(kind="meters", title="Water now", table=TABLE)
