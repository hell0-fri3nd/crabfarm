from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from langchain_core.runnables import RunnableConfig

from app.core import AuthUser, settings
from app.crab_management.logs import Logs
from app.devices.water_sensors import WaterSensorName, normal_range_label
from ...schemas import ChartTable
from ..charts import SENSOR_UNITS
from ..proposals import to_clock

PAGE_LIMIT = 100
CHART_SHOWN = (
    "The user sees this data under your answer as a chart (as a table when as_table is set). "
    "Don't repeat the rows and don't write a table; say what stands out, with the numbers that matter."
)


def get_actor(config: RunnableConfig) -> AuthUser:
    return config["configurable"]["actor"]


def get_farm_zone() -> ZoneInfo:
    return ZoneInfo(settings.farm_time_zone)


def to_farm_day(moment: datetime) -> str:
    local = moment.astimezone(get_farm_zone())
    return f"{local:%b} {local.day}"


def to_farm_time(moment: datetime) -> str:
    local = moment.astimezone(get_farm_zone())
    return f"{local:%b} {local.day}, {to_clock(local.time())}"


def to_farm_clock(moment: datetime) -> str:
    """The "now" every prompt gives the model, weekday and year included so it can reason about dates."""
    local = moment.astimezone(get_farm_zone())
    return f"{local:%A, %B} {local.day}, {local.year}, {to_clock(local.time())}"


def to_forecast_day(log: Logs) -> str:
    """A forecast row is stamped with its day at 00:00 UTC, so only the date means anything."""
    day = log.created_at.astimezone(timezone.utc)
    return f"{day:%b} {day.day}"


def to_sensor_value(sensor: WaterSensorName, value: float) -> str:
    return f"{value:g} {SENSOR_UNITS[sensor]}".strip()


def to_sensor_line(sensor: WaterSensorName, value: float, status: str) -> str:
    return f"- {sensor.value}: {to_sensor_value(sensor, value)} ({status}; normal {normal_range_label(sensor)})"


def to_cage_order(name: str) -> tuple[str, int, str]:
    """A1, A2 … A10, B1: by group letter, then by number."""
    number = name[1:]
    return name[:1], int(number) if number.isdigit() else 0, name


def to_markdown(table: ChartTable) -> str:
    """The table as the model reads it; the user gets the same rows on the chart card."""
    lines = [table.columns, ["---"] * len(table.columns), *table.rows]
    return "\n".join(f"| {' | '.join(line)} |" for line in lines)


def with_chart_note(content: str, chart: dict | None) -> str:
    return f"{content}\n{CHART_SHOWN}" if chart else content
