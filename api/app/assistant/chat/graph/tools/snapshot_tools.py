import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from itertools import groupby
from operator import attrgetter
from threading import Lock

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from sqlalchemy.exc import SQLAlchemyError

from app.core import AuthUser, settings
from app.core.database import SessionFactory
from app.crab_management.logs import (
    ListLogsQuery,
    Logs,
    LogServices,
    ModelStatus,
    ModelStatusServices,
)
from app.devices.water_sensors import LatestWaterReading, normal_range_label
from .crab_tools import (
    load_coming_forecast,
    load_crab_names,
    to_last_forecast_days,
    to_model_line,
)
from .shared import (
    get_actor,
    to_cage_order,
    to_farm_day,
    to_farm_time,
    to_forecast_day,
    to_sensor_value,
)
from .water_tools import WaterNow, read_water_now

logger = logging.getLogger(__name__)

NAMED_CRABS = 8
NOTHING_STANDS_OUT = "Nothing stands out: the water is in range and every measured crab kept or gained weight."
NO_FORECAST = "No growth forecast is saved for the coming days."
MODEL_HIGHLIGHTS = {
    "missing": "The growth model isn't trained yet, so no forecast can be run.",
    "due": "The growth model is due for retraining.",
}


class SnapshotError(Exception):
    """The farm's data couldn't be read, so there is nothing to base a recommendation on."""


def to_change(value: float) -> str:
    return f"{round(value, 1):+g}"


def to_names(names: Sequence[str]) -> str:
    listed = ", ".join(names[:NAMED_CRABS])
    return f"{listed} and {len(names) - NAMED_CRABS} more" if len(names) > NAMED_CRABS else listed


@dataclass(slots=True, frozen=True)
class CrabGrowth:
    """One crab's measured logs in the period, oldest first, next to its furthest saved forecast day."""

    name: str
    logs: Sequence[Logs]
    forecast: Logs | None

    @property
    def first(self) -> Logs:
        return self.logs[0]

    @property
    def latest(self) -> Logs:
        return self.logs[-1]

    @property
    def weight_change(self) -> float:
        return float(self.latest.weight_g - self.first.weight_g)

    @property
    def width_change(self) -> float:
        return float(self.latest.width_mm - self.first.width_mm)

    @property
    def has_lost_weight(self) -> bool:
        return len(self.logs) > 1 and self.weight_change < 0

    def __str__(self) -> str:
        latest = self.latest
        batch = f" (batch {latest.batch_id})" if latest.batch_id else ""
        measured = f"{float(latest.width_mm):g} mm, {float(latest.weight_g):g} g on {to_farm_day(latest.created_at)}"
        change = (
            f"{to_change(self.width_change)} mm, {to_change(self.weight_change)} g "
            f"since {to_farm_day(self.first.created_at)} ({len(self.logs)} logged days)"
            if len(self.logs) > 1
            else "only one logged day in the period"
        )
        forecast = (
            f"; forecast for {to_forecast_day(self.forecast)}: "
            f"{float(self.forecast.width_mm):g} mm, {float(self.forecast.weight_g):g} g"
            if self.forecast
            else ""
        )
        return f"- {self.name}{batch}: {measured}; {change}{forecast}"


@dataclass(slots=True, frozen=True)
class FarmSnapshot:
    """What every recommendation rests on, read at one moment: the water now, the measured crab logs
    and the saved forecast, plus the few facts that stand out."""

    built_at: datetime
    water: str
    growth: str
    highlights: tuple[str, ...]

    @property
    def standing_out(self) -> str:
        return "\n".join(f"- {line}" for line in self.highlights or (NOTHING_STANDS_OUT,))

    def __str__(self) -> str:
        return (
            f"Farm snapshot at {to_farm_time(self.built_at)}.\n\n"
            f"Water\n{self.water}\n\n"
            f"Crab logs and forecast\n{self.growth}\n\n"
            f"What stands out\n{self.standing_out}"
        )


def to_crab_growth(names: dict[int, str], measured: Sequence[Logs], last_forecast: dict[int, Logs]) -> list[CrabGrowth]:
    """`measured` comes ordered by crab, then oldest first (`LogServices.list_measured`)."""
    crabs = [
        CrabGrowth(names.get(crab_id, f"crab {crab_id}"), list(crab_logs), last_forecast.get(crab_id))
        for crab_id, crab_logs in groupby(measured, key=attrgetter("crab_id"))
    ]
    return sorted(crabs, key=lambda crab: to_cage_order(crab.name))


def to_unmeasured(names: dict[int, str], crabs: Sequence[CrabGrowth]) -> list[str]:
    measured = {crab.name for crab in crabs}
    return sorted((name for name in names.values() if name not in measured), key=to_cage_order)


def to_water_highlights(water: WaterNow) -> list[str]:
    if not water.sensors:
        return ["The water sensors aren't sending readings, and no reading has been saved yet."]

    quiet = (
        []
        if water.is_live
        else [f"The water sensors aren't sending live readings; the last saved reading is from {to_farm_time(water.measured_at)}."]
    )
    return quiet + [
        f"{now.sensor.value} is {to_sensor_value(now.sensor, now.value)} "
        f"({now.status}; normal {normal_range_label(now.sensor)})."
        for now in water.outside_normal
    ]


def to_unmeasured_line(last_measured: Logs | None, days: int) -> str:
    since = f" The last one is from {to_farm_day(last_measured.created_at)}." if last_measured else ""
    return f"No crab has a measured log in the last {days} days.{since}"


def to_growth_highlights(
    crabs: Sequence[CrabGrowth],
    unmeasured: Sequence[str],
    last_measured: Logs | None,
    has_forecast: bool,
    model_state: str,
    days: int,
) -> list[str]:
    lost = [
        f"{crab.name} lost {abs(round(crab.weight_change, 1)):g} g since {to_farm_day(crab.first.created_at)} "
        f"({float(crab.first.weight_g):g} g to {float(crab.latest.weight_g):g} g)."
        for crab in crabs
        if crab.has_lost_weight
    ]
    highlights = lost[:NAMED_CRABS]
    if len(lost) > NAMED_CRABS:
        highlights.append(f"{len(lost) - NAMED_CRABS} more crabs lost weight in the last {days} days.")

    if not crabs:
        highlights.append(to_unmeasured_line(last_measured, days))
    elif unmeasured:
        subject = "1 crab has" if len(unmeasured) == 1 else f"{len(unmeasured)} crabs have"
        highlights.append(f"{subject} no measured log in the last {days} days: {to_names(unmeasured)}.")

    if not has_forecast:
        highlights.append(NO_FORECAST)
    if model_highlight := MODEL_HIGHLIGHTS.get(model_state):
        highlights.append(model_highlight)
    return highlights


def to_growth_text(
    crabs: Sequence[CrabGrowth],
    unmeasured: Sequence[str],
    last_measured: Logs | None,
    has_forecast: bool,
    model: ModelStatus,
    days: int,
) -> str:
    lines = [
        f"Measured logs from the last {days} days, one line per crab: its latest log, the change since its first log "
        "in the period, and its furthest saved forecast day.",
        to_model_line(model),
        *(str(crab) for crab in crabs),
    ]
    if not crabs:
        lines.append(to_unmeasured_line(last_measured, days))
    elif unmeasured:
        lines.append(f"No measured log in the last {days} days: {to_names(unmeasured)}.")
    if not has_forecast:
        lines.append(NO_FORECAST)
    return "\n".join(lines)


def __load_last_measured(logs: LogServices, actor: AuthUser) -> Logs | None:
    """When nobody was measured in the period, how long ago the last log was is the useful fact."""
    result = logs.list(ListLogsQuery(log_type="actual", size=1, sort="-created_at"), actor)
    return result.details.items[0] if result and result.details and result.details.items else None


def build_farm_snapshot(actor: AuthUser, latest_water: LatestWaterReading | None) -> FarmSnapshot:
    now = datetime.now(timezone.utc)
    days = settings.assistant_growth_days
    water = read_water_now(actor, latest_water)
    names = load_crab_names(actor)
    with SessionFactory() as db:
        logs = LogServices(db)
        measured = logs.list_measured(since=now - timedelta(days=days))
        last_forecast = to_last_forecast_days(load_coming_forecast(logs, actor))
        last_measured = measured[-1] if measured else __load_last_measured(logs, actor)
        model = ModelStatusServices(db).snapshot()

    crabs = to_crab_growth(names, measured, last_forecast)
    unmeasured = to_unmeasured(names, crabs)
    has_forecast = bool(last_forecast)
    return FarmSnapshot(
        built_at=now,
        water=str(water),
        growth=to_growth_text(crabs, unmeasured, last_measured, has_forecast, model, days),
        highlights=(
            *to_water_highlights(water),
            *to_growth_highlights(crabs, unmeasured, last_measured, has_forecast, model.state, days),
        ),
    )


class FarmSnapshots:
    """Keeps one snapshot for `assistant_snapshot_seconds`. The briefing, the snapshot tool and every answer's
    follow-ups read it, and each build is several audited reads, so a chat shares one."""

    def __init__(self, latest_water: LatestWaterReading | None = None):
        self.latest_water = latest_water
        self._snapshot: FarmSnapshot | None = None
        self._lock = Lock()

    def get(self, actor: AuthUser, now: datetime | None = None) -> FarmSnapshot:
        now = now or datetime.now(timezone.utc)
        max_age = timedelta(seconds=settings.assistant_snapshot_seconds)
        with self._lock:
            if self._snapshot and now - self._snapshot.built_at < max_age:
                return self._snapshot
            try:
                self._snapshot = build_farm_snapshot(actor, self.latest_water)
            except SQLAlchemyError as error:
                logger.exception("Reading the farm snapshot failed")
                raise SnapshotError("The farm's data couldn't be read") from error
            return self._snapshot


@tool
def get_farm_snapshot(config: RunnableConfig) -> str:
    """The whole farm in one read: the water now (all six sensors with status), each crab's latest measured log
    and its change over the last two weeks, each crab's saved forecast, and what stands out.
    Call it before you recommend what to do, and for "how is the farm" or "what should I do today"."""
    try:
        return str(config["configurable"]["snapshots"].get(get_actor(config)))
    except SnapshotError:
        return "The farm's data couldn't be read right now."
