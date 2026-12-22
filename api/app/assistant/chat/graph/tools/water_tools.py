from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import fmean

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.core import AuthUser, settings
from app.core.database import SessionFactory
from app.devices.water_sensors import (
    LatestWaterReading,
    ListWaterSensorLogsQuery,
    WaterSensorLogs,
    WaterSensorLogServices,
    WaterSensorName,
    WaterSensorThresholdRead,
    WaterSensorThresholdServices,
    normal_range_label,
)
from ...schemas import ChartMeter, ChartTable
from ..charts import (
    SENSOR_LABELS,
    build_chart,
    build_sensor_panel,
    build_table,
    to_sensor_title,
)
from .shared import (
    PAGE_LIMIT,
    SENSOR_UNITS,
    get_actor,
    get_farm_zone,
    to_farm_time,
    to_sensor_line,
    to_sensor_value,
    with_chart_note,
)

READING_FIELDS = {
    WaterSensorName.TEMPERATURE: "temperature_c",
    WaterSensorName.PH: "ph",
    WaterSensorName.SALINITY: "salinity_ppt",
    WaterSensorName.AMMONIA: "ammonia_mg_l",
    WaterSensorName.TURBIDITY: "turbidity_ntu",
    WaterSensorName.OXYGEN: "do_mg_l",
}
SENSOR_ALIASES = {"do": "oxygen", "dissolved oxygen": "oxygen", "dissolved_oxygen": "oxygen", "temp": "temperature"}
MAX_HISTORY_HOURS = 24 * 30
FLAGGED_ROWS = 20
NORMAL = "normal"


@dataclass(slots=True, frozen=True)
class SensorNow:
    sensor: WaterSensorName
    value: float
    status: str


@dataclass(slots=True, frozen=True)
class WaterNow:
    """The water as the assistant may describe it: live, or the last saved reading while the sensors are quiet."""

    is_live: bool
    measured_at: datetime | None
    sensors: tuple[SensorNow, ...]

    @property
    def outside_normal(self) -> tuple[SensorNow, ...]:
        return tuple(sensor for sensor in self.sensors if sensor.status != NORMAL)

    def __str__(self) -> str:
        if not self.sensors:
            return "The water sensors aren't sending readings right now, and no reading has been saved yet."

        lines = "\n".join(to_sensor_line(now.sensor, now.value, now.status) for now in self.sensors)
        if self.is_live:
            return f"Live reading at {to_farm_time(self.measured_at)}:\n{lines}"
        return (
            "The water sensors aren't sending live readings right now. "
            f"The last saved reading is from {to_farm_time(self.measured_at)}:\n{lines}"
        )


def __latest_logged(actor: AuthUser) -> Sequence[WaterSensorLogs]:
    with SessionFactory() as db:
        result = WaterSensorLogServices(db).list(
            ListWaterSensorLogsQuery(size=len(WaterSensorName), sort="-measured_at"), actor
        )
    logs = result.details.items if result and result.details else []
    return [log for log in logs if log.slot_at == logs[0].slot_at]


def read_water_now(actor: AuthUser, latest: LatestWaterReading | None) -> WaterNow:
    if latest is not None and latest.is_live() and (reading := latest.reading):
        sensors = tuple(
            SensorNow(sensor, getattr(reading, READING_FIELDS[sensor]), reading.statuses[sensor].value)
            for sensor in WaterSensorName
        )
        return WaterNow(is_live=True, measured_at=reading.received_at, sensors=sensors)

    sensor_order = list(WaterSensorName)
    logs = sorted(__latest_logged(actor), key=lambda log: sensor_order.index(log.sensor))
    sensors = tuple(SensorNow(log.sensor, float(log.value), log.status.value) for log in logs)
    return WaterNow(is_live=False, measured_at=logs[0].measured_at if logs else None, sensors=sensors)


def build_water_now_chart(
    water: WaterNow, thresholds: Sequence[WaterSensorThresholdRead], as_table: bool
) -> dict | None:
    """A meter per sensor: its value against the farm's own bands."""
    if not water.sensors:
        return None

    bands = {threshold.sensor: threshold for threshold in thresholds}
    meters = [
        ChartMeter(
            sensor=now.sensor.value,
            value=now.value,
            status=now.status,
            warning=threshold.warning,
            danger=threshold.danger,
            normal_min=threshold.normal_min,
            normal_max=threshold.normal_max,
            normal_range=threshold.normal_range,
        )
        for now in water.sensors
        if (threshold := bands.get(now.sensor))
    ]
    rows = [
        [
            SENSOR_LABELS[now.sensor],
            to_sensor_value(now.sensor, now.value),
            now.status.capitalize(),
            normal_range_label(now.sensor),
        ]
        for now in water.sensors
    ]
    title = "Water now" if water.is_live else f"Water · saved {to_farm_time(water.measured_at)}"
    return build_chart(title, build_table(["Sensor", "Value", "Status", "Normal range"], rows), as_table, meters=meters)


@tool(response_format="content_and_artifact")
def get_current_water(config: RunnableConfig, as_table: bool = False) -> tuple[str, dict | None]:
    """The water readings right now for all six sensors (temperature, pH, salinity, ammonia, turbidity, oxygen),
    each with its status (normal, warning, danger) and normal range. The user sees them as meters under your answer.
    Set `as_table` only when the user asks for a table. Use it for any question about the water now."""
    water = read_water_now(get_actor(config), config["configurable"].get("latest_water"))
    chart = build_water_now_chart(water, WaterSensorThresholdServices().list().details or [], as_table)
    return with_chart_note(str(water), chart), chart


def __to_sensor(name: str | None) -> WaterSensorName | None:
    if not name:
        return None
    cleaned = name.strip().lower()
    return WaterSensorName(SENSOR_ALIASES.get(cleaned, cleaned))


def __summarise(sensor: WaterSensorName, logs: Sequence[WaterSensorLogs]) -> str:
    values = [float(log.value) for log in logs]
    newest, oldest = logs[0], logs[-1]
    not_normal = sum(log.status.value != NORMAL for log in logs)
    return (
        f"- {sensor.value}: now {to_sensor_value(sensor, values[0])}, was {to_sensor_value(sensor, values[-1])} "
        f"at {to_farm_time(oldest.measured_at)}; min {min(values):g}, max {max(values):g}, average {fmean(values):.2f}; "
        f"{not_normal} of {len(logs)} readings outside normal ({normal_range_label(sensor)}); "
        f"latest at {to_farm_time(newest.measured_at)}"
    )


def __to_history_cell(log: WaterSensorLogs | None) -> str:
    if log is None:
        return "—"
    value = f"{float(log.value):g}"
    return value if log.status.value == NORMAL else f"{value} ({log.status.value})"


def build_history_chart(
    sensor: WaterSensorName | None,
    hours: int,
    logs: Sequence[WaterSensorLogs],
    as_table: bool,
    is_cut: bool = False,
) -> tuple[ChartTable, dict | None]:
    """A line per sensor that has readings, and a table with one row per reading time, newest first.
    `is_cut` says the logs stop short of the hours asked for, so the title names what they do cover."""
    zone = get_farm_zone()
    oldest_first = sorted(logs, key=lambda log: log.measured_at)
    by_sensor = {name: [log for log in oldest_first if log.sensor == name] for name in WaterSensorName}
    present = [name for name, rows in by_sensor.items() if rows]
    panels = [panel for name in present if (panel := build_sensor_panel(name, by_sensor[name], zone))]

    readings = {(log.slot_at, log.sensor): log for log in logs}
    measured_at = {log.slot_at: log.measured_at for log in logs}
    slots = sorted(measured_at, reverse=True)
    rows = [
        [to_farm_time(measured_at[slot]), *(__to_history_cell(readings.get((slot, name))) for name in present)]
        for slot in slots[: settings.assistant_table_rows]
    ]
    table = build_table(["When", *(to_sensor_title(name) for name in present)], rows, len(slots), "reading times")
    subject = SENSOR_LABELS[sensor] if sensor else "Water"
    covered = f"since {to_farm_time(oldest_first[0].measured_at)}" if is_cut and oldest_first else f"last {hours} h"
    return table, build_chart(f"{subject} · {covered}", table, as_table, panels=panels)


@tool(response_format="content_and_artifact")
def get_water_history(
    config: RunnableConfig, sensor: str | None = None, hours: int = 24, as_table: bool = False
) -> tuple[str, dict | None]:
    """Saved water readings (one per sensor every 30 minutes) for the last `hours` (default 24, at most 720).
    `sensor` is one of temperature, ph, salinity, ammonia, turbidity, oxygen; leave it out for all six.
    Returns a per-sensor summary (trend, min, max, average) plus the readings that were outside normal.
    The user sees each sensor's line under your answer. Set `as_table` only when the user asks for a table.
    Use it for "why did X drop", trends, and what happened earlier."""
    try:
        wanted = __to_sensor(sensor)
    except ValueError:
        return f"There's no sensor called {sensor}. The sensors are: {', '.join(s.value for s in WaterSensorName)}.", None

    hours = min(max(hours, 1), MAX_HISTORY_HOURS)
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    logs: list[WaterSensorLogs] = []
    total = 0
    with SessionFactory() as db:
        services = WaterSensorLogServices(db)
        for page in range(1, 6):
            result = services.list(
                ListWaterSensorLogsQuery.model_validate(
                    {"sensor": [wanted] if wanted else None, "from": since, "page": page, "size": PAGE_LIMIT}
                ),
                get_actor(config),
            )
            if not result or not result.details:
                return "The sensor logs couldn't be read right now.", None
            logs += result.details.items
            total = result.details.total
            if len(logs) >= total:
                break

    if not logs:
        return f"No sensor readings were saved in the last {hours} hours.", None

    by_sensor = {name: [log for log in logs if log.sensor == name] for name in WaterSensorName}
    summary = [__summarise(name, rows) for name, rows in by_sensor.items() if rows]
    flagged = [log for log in logs if log.status.value != NORMAL][:FLAGGED_ROWS]
    flagged_lines = [
        f"- {to_farm_time(log.measured_at)}: {log.sensor.value} "
        f"{to_sensor_value(log.sensor, float(log.value))} ({log.status.value})"
        for log in flagged
    ]
    outside = "\n".join(flagged_lines) if flagged_lines else "- none"
    is_cut = len(logs) < total
    _, chart = build_history_chart(wanted, hours, logs, as_table, is_cut)
    covered = (
        f"Only the newest {len(logs)} of {total} readings were loaded, back to {to_farm_time(logs[-1].measured_at)}. "
        "Say so, and ask about one sensor or fewer hours to see further back."
        if is_cut
        else f"Last {hours} hours"
    )
    content = f"{covered}, newest first.\nSummary:\n" + "\n".join(summary) + f"\nOutside normal:\n{outside}"
    return with_chart_note(content, chart), chart


def __to_bands(limits: list) -> str:
    def edge(value: float | None) -> str:
        return "…" if value is None else f"{value:g}"

    return ", ".join(f"{edge(low)}–{edge(high)}" for low, high in limits) or "none"


@tool
def get_water_thresholds() -> str:
    """The farm's configured normal, warning and danger ranges for every water sensor."""
    thresholds = WaterSensorThresholdServices().list().details or []
    return "\n".join(
        f"- {item.sensor.value} ({SENSOR_UNITS[item.sensor] or 'no unit'}): normal {item.normal_range}; "
        f"warning {__to_bands(item.warning)}; danger {__to_bands(item.danger)}"
        for item in thresholds
    )
