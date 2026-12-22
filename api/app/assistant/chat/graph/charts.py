from collections.abc import Callable, Sequence
from datetime import (
    date,
    datetime,
    timezone,
)
from itertools import batched
from math import ceil
from statistics import fmean
from zoneinfo import ZoneInfo

from app.crab_management.logs import Logs
from app.devices.water_sensors import (
    WaterSensorLogs,
    WaterSensorName,
    normal_band,
    normal_range_label,
)
from ..schemas import (
    ChartBand,
    ChartEvent,
    ChartMeter,
    ChartPanel,
    ChartSeries,
    ChartTable,
)
from .proposals import to_clock

MAX_POINTS = 96
SENSOR_LABELS = {
    WaterSensorName.TEMPERATURE: "Temperature",
    WaterSensorName.PH: "pH",
    WaterSensorName.SALINITY: "Salinity",
    WaterSensorName.AMMONIA: "Ammonia",
    WaterSensorName.TURBIDITY: "Turbidity",
    WaterSensorName.OXYGEN: "Oxygen",
}
SENSOR_UNITS = {
    WaterSensorName.TEMPERATURE: "°C",
    WaterSensorName.PH: "",
    WaterSensorName.SALINITY: "ppt",
    WaterSensorName.AMMONIA: "mg/L",
    WaterSensorName.TURBIDITY: "NTU",
    WaterSensorName.OXYGEN: "mg/L",
}
STATUS_ORDER = ("normal", "warning", "danger")
MEASURES = (("weight_g", "Weight (g)", "g"), ("width_mm", "Width (mm)", "mm"))


def to_day_label(day: date) -> str:
    return f"{day:%b} {day.day}"


def to_sensor_title(sensor: WaterSensorName) -> str:
    unit = SENSOR_UNITS[sensor]
    return f"{SENSOR_LABELS[sensor]} ({unit})" if unit else SENSOR_LABELS[sensor]


def __to_amount(value: float, unit: str, is_signed: bool = False) -> str:
    number = f"{round(value, 2):+g}" if is_signed else f"{round(value, 2):g}"
    return f"{number} {unit}".strip()


def __to_time_label(moment: datetime, with_day: bool) -> str:
    clock = to_clock(moment.time())
    return f"{to_day_label(moment.date())}, {clock}" if with_day else clock


def build_table(
    columns: Sequence[str], rows: Sequence[Sequence[str]], total: int | None = None, noun: str = "rows"
) -> ChartTable:
    note = f"Showing {len(rows)} of {total} {noun}" if total is not None and total > len(rows) else None
    return ChartTable(columns=list(columns), rows=[list(row) for row in rows], note=note)


def __to_day_values(logs: Sequence[Logs], measure: str, to_day: Callable[[Logs], date]) -> dict[date, float]:
    """One value per day; a later log of the same day replaces an earlier one."""
    values: dict[date, float] = {}
    for log in sorted(logs, key=lambda log: log.created_at):
        if (value := getattr(log, measure)) is not None:
            values[to_day(log)] = round(float(value), 2)
    return values


def __to_growth_summary(measured: dict[date, float], predicted: dict[date, float], unit: str) -> str:
    latest_day = max(measured, default=None)
    forecast_day = max(predicted, default=None)
    forecast = (
        f"Forecast {__to_amount(predicted[forecast_day], unit)} by {to_day_label(forecast_day)}"
        if forecast_day is not None
        else ""
    )
    if latest_day is None:
        return f"{forecast}."

    latest = f"Latest {__to_amount(measured[latest_day], unit)} on {to_day_label(latest_day)}"
    if forecast_day is not None and forecast_day > latest_day:
        change = __to_amount(predicted[forecast_day] - measured[latest_day], unit, is_signed=True)
        return f"{latest}. {forecast} ({change})."

    first_day = min(measured)
    if first_day == latest_day:
        return f"{latest}."
    change = __to_amount(measured[latest_day] - measured[first_day], unit, is_signed=True)
    return f"{latest} ({change} since {to_day_label(first_day)})."


def build_growth_panels(actual: Sequence[Logs], forecast: Sequence[Logs], zone: ZoneInfo) -> list[ChartPanel]:
    """Weight and width by day: measured logs on the farm's calendar, forecast rows on the day they are stamped with."""
    panels = []
    for measure, title, unit in MEASURES:
        measured = __to_day_values(actual, measure, lambda log: log.created_at.astimezone(zone).date())
        predicted = __to_day_values(forecast, measure, lambda log: log.created_at.astimezone(timezone.utc).date())
        days = sorted(measured.keys() | predicted.keys())
        if not days:
            continue
        lines = (("Actual", "solid", measured), ("Forecast", "dashed", predicted))
        panels.append(
            ChartPanel(
                mark="line",
                title=title,
                summary=__to_growth_summary(measured, predicted, unit),
                unit=unit,
                labels=[to_day_label(day) for day in days],
                series=[
                    ChartSeries(name=name, style=style, values=[values.get(day) for day in days])
                    for name, style, values in lines
                    if values
                ],
            )
        )
    return panels


def __to_bar_summary(names: Sequence[str], values: Sequence[float | None], unit: str, is_change: bool) -> str:
    known = [(name, value) for name, value in zip(names, values) if value is not None]
    highest = max(known, key=lambda crab: crab[1])
    lowest = min(known, key=lambda crab: crab[1])
    if len(known) == 1:
        return f"{highest[0]}: {__to_amount(highest[1], unit, is_change)}."
    return (
        f"{highest[0]} is highest at {__to_amount(highest[1], unit, is_change)}, "
        f"{lowest[0]} lowest at {__to_amount(lowest[1], unit, is_change)}."
    )


def build_crab_bar_panels(
    names: Sequence[str],
    weights: Sequence[float | None],
    widths: Sequence[float | None],
    weight_title: str,
    width_title: str,
    is_change: bool = False,
) -> list[ChartPanel]:
    """One bar per crab, a panel per measure; a measure no crab has gets no panel."""
    panels = []
    for title, unit, values in ((weight_title, "g", weights), (width_title, "mm", widths)):
        rounded = [None if value is None else round(float(value), 2) for value in values]
        if all(value is None for value in rounded):
            continue
        panels.append(
            ChartPanel(
                mark="bar",
                title=title,
                summary=__to_bar_summary(names, rounded, unit, is_change),
                unit=unit,
                labels=list(names),
                series=[ChartSeries(name=title, values=rounded)],
            )
        )
    return panels


def build_sensor_panel(sensor: WaterSensorName, logs: Sequence[WaterSensorLogs], zone: ZoneInfo) -> ChartPanel | None:
    """One sensor's saved readings, oldest first. A long range is averaged into at most MAX_POINTS points,
    each keeping the worst status it covers."""
    if not logs:
        return None

    unit = SENSOR_UNITS[sensor]
    first, last = logs[0].measured_at.astimezone(zone), logs[-1].measured_at.astimezone(zone)
    with_day = first.date() != last.date()
    buckets = list(batched(logs, ceil(len(logs) / MAX_POINTS)))
    readings = [float(log.value) for log in logs]
    outside = sum(log.status.value != STATUS_ORDER[0] for log in logs)
    low, high = normal_band(sensor)
    return ChartPanel(
        mark="line",
        title=to_sensor_title(sensor),
        summary=(
            f"Latest {__to_amount(readings[-1], unit)}. Min {min(readings):g}, max {max(readings):g}. "
            f"{outside} of {len(logs)} readings outside normal ({normal_range_label(sensor)}). "
            f"Since {__to_time_label(first, with_day=True)}."
        ),
        unit=unit,
        labels=[__to_time_label(bucket[0].measured_at.astimezone(zone), with_day) for bucket in buckets],
        series=[
            ChartSeries(
                name=SENSOR_LABELS[sensor],
                values=[round(fmean(float(log.value) for log in bucket), 3) for bucket in buckets],
            )
        ],
        band=None if low is None and high is None else ChartBand(min=low, max=high),
        statuses=[max((log.status.value for log in bucket), key=STATUS_ORDER.index) for bucket in buckets],
    )


def build_chart(
    title: str,
    table: ChartTable,
    as_table: bool,
    panels: Sequence[ChartPanel] | None = None,
    meters: Sequence[ChartMeter] | None = None,
) -> dict | None:
    """The tool artifact the chat turns into a `chart` event, or None when there is nothing to plot."""
    if not panels and not meters:
        return None
    chart = ChartEvent(
        kind="meters" if meters else "series",
        view="table" if as_table else "chart",
        title=title,
        panels=list(panels) if panels else None,
        meters=list(meters) if meters else None,
        table=table,
    )
    return chart.model_dump(mode="json", exclude_none=True)
