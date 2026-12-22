from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Literal

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.core import AuthUser, settings
from app.core.database import SessionFactory
from app.crab_management.crab import CrabServices
from app.crab_management.logs import (
    ListLogsQuery,
    Logs,
    LogServices,
    LogType,
    ModelStatus,
    ModelStatusServices,
)
from ...schemas import ChartTable
from ..charts import (
    build_chart,
    build_crab_bar_panels,
    build_growth_panels,
    build_table,
)
from .shared import (
    PAGE_LIMIT,
    get_actor,
    get_farm_zone,
    to_cage_order,
    to_farm_day,
    to_farm_time,
    to_forecast_day,
    to_markdown,
    with_chart_note,
)

MAX_LOG_DAYS = 365
FORECAST_PAGES = 3
UNKNOWN_CRAB = "There's no crab called {}. Crabs are named after their cages, A1 to E5."
MISSING = "—"

type LogTypeName = Literal["actual", "prediction"]


def load_crab_names(actor: AuthUser) -> dict[int, str]:
    with SessionFactory() as db:
        result = CrabServices(db).list(actor)
    return {crab.id: crab.name for crab in (result.details or [])} if result else {}


def load_coming_forecast(logs: LogServices, actor: AuthUser, crab_id: int | None = None) -> list[Logs]:
    """Prediction logs from today (farm time) on, newest first. A farm-wide forecast is more than one page."""
    today = datetime.now(get_farm_zone()).replace(hour=0, minute=0, second=0, microsecond=0)
    predictions: list[Logs] = []
    for page in range(1, FORECAST_PAGES + 1):
        result = logs.list(
            ListLogsQuery.model_validate(
                {
                    "crab_id": crab_id,
                    "log_type": "prediction",
                    "from": today,
                    "page": page,
                    "size": PAGE_LIMIT,
                    "sort": "-created_at",
                }
            ),
            actor,
        )
        if not result or not result.details:
            break
        predictions += result.details.items
        if len(predictions) >= result.details.total:
            break
    return predictions


def to_last_forecast_days(predictions: list[Logs]) -> dict[int, Logs]:
    """Each crab's furthest forecast day, from predictions listed newest first."""
    last_days: dict[int, Logs] = {}
    for log in predictions:
        last_days.setdefault(log.crab_id, log)
    return last_days


def to_model_line(model: ModelStatus) -> str:
    trained = f", trained {to_farm_time(model.trained_at)}" if model.trained_at else ""
    return f"Growth model: {model.state}{trained}."


def __find_crab(names: dict[int, str], crab: str) -> int | None:
    wanted = crab.strip().upper()
    return next((crab_id for crab_id, name in names.items() if name == wanted), None)


def __to_cell(value) -> str:
    return MISSING if value is None else f"{float(value):g}"


def __to_kind(log: Logs) -> str:
    return "Forecast" if log.log_type is LogType.PREDICTION else "Actual"


def __to_day(log: Logs) -> str:
    return to_forecast_day(log) if log.log_type is LogType.PREDICTION else to_farm_day(log.created_at)


def __to_moment(log: Logs) -> str:
    return to_forecast_day(log) if log.log_type is LogType.PREDICTION else to_farm_time(log.created_at)


def __to_change(forecast, measured) -> float | None:
    return None if forecast is None or measured is None else float(forecast - measured)


def __to_crab_forecast_table(measured: Sequence[Logs], predictions: Sequence[Logs]) -> ChartTable:
    days = [*measured, *sorted(predictions, key=lambda log: log.created_at)]
    rows = [
        [__to_day(log), __to_kind(log), __to_cell(log.width_mm), __to_cell(log.weight_g)]
        for log in days
    ]
    return build_table(["Day", "Type", "Width (mm)", "Weight (g)"], rows)


def build_forecast_chart(
    crab: str | None,
    names: dict[int, str],
    measured: Sequence[Logs],
    predictions: Sequence[Logs],
    as_table: bool,
) -> tuple[ChartTable, dict | None]:
    """`measured` comes oldest first per crab, `predictions` newest first. One crab is a line per measure;
    every crab is a bar per crab, its forecast change from its latest measured log."""
    if crab:
        table = __to_crab_forecast_table(measured, predictions)
        panels = build_growth_panels(measured, predictions, get_farm_zone()) if predictions else []
        return table, build_chart(f"Growth forecast · {crab}", table, as_table, panels=panels)

    latest_measured = {log.crab_id: log for log in measured}
    last_days = sorted(
        to_last_forecast_days(predictions).values(),
        key=lambda log: to_cage_order(names.get(log.crab_id, str(log.crab_id))),
    )[: settings.assistant_table_rows]
    crab_names = [names.get(log.crab_id, str(log.crab_id)) for log in last_days]
    latest = [latest_measured.get(log.crab_id) for log in last_days]
    rows = [
        [
            name,
            to_forecast_day(log),
            __to_cell(log.width_mm),
            __to_cell(log.weight_g),
            MISSING
            if actual is None
            else f"{__to_cell(actual.width_mm)} mm, {__to_cell(actual.weight_g)} g ({to_farm_time(actual.created_at)})",
        ]
        for name, log, actual in zip(crab_names, last_days, latest)
    ]
    table = build_table(["Crab", "Forecast day", "Width (mm)", "Weight (g)", "Latest measured"], rows)
    panels = build_crab_bar_panels(
        crab_names,
        [__to_change(log.weight_g, actual and actual.weight_g) for log, actual in zip(last_days, latest)],
        [__to_change(log.width_mm, actual and actual.width_mm) for log, actual in zip(last_days, latest)],
        "Forecast weight change (g)",
        "Forecast width change (mm)",
        is_change=True,
    ) or build_crab_bar_panels(
        # No crab was measured recently, so there is no change to show: the forecast itself is still worth a card
        crab_names,
        [log.weight_g for log in last_days],
        [log.width_mm for log in last_days],
        "Forecast weight (g)",
        "Forecast width (mm)",
    )
    return table, build_chart("Growth forecast · all crabs", table, as_table, panels=panels)


def __to_newest_values(logs: Sequence[Logs], measure: str) -> dict[int, float]:
    """Each crab's newest value of one measure, from logs listed newest first."""
    newest: dict[int, float] = {}
    for log in logs:
        if (value := getattr(log, measure)) is not None:
            newest.setdefault(log.crab_id, float(value))
    return newest


def build_logs_chart(
    subject: str,
    is_one_crab: bool,
    names: dict[int, str],
    logs: Sequence[Logs],
    total: int,
    log_type: LogTypeName | None,
    as_table: bool,
    measured: Sequence[Logs] | None = None,
) -> tuple[ChartTable, dict | None]:
    """`logs` is the listed page, newest first. One crab is a line per measure; several crabs are a bar per crab,
    its newest measured log (its newest forecast when only forecasts were asked for or found).
    `measured` is every measured log of the period: the page holds the newest rows only, so it can miss crabs."""
    rows = [
        [
            names.get(log.crab_id, str(log.crab_id)),
            MISSING if log.batch_id is None else str(log.batch_id),
            __to_kind(log),
            __to_cell(log.width_mm),
            __to_cell(log.weight_g),
            __to_moment(log),
        ]
        for log in logs
    ]
    table = build_table(["Crab", "Batch", "Type", "Width (mm)", "Weight (g)", "When"], rows, total, "logs")
    title = f"Crab logs · {subject}"
    actual = [log for log in logs if log.log_type is LogType.ACTUAL]
    forecast = [log for log in logs if log.log_type is LogType.PREDICTION]
    if is_one_crab:
        return table, build_chart(title, table, as_table, panels=build_growth_panels(actual, forecast, get_farm_zone()))

    actual = sorted(measured, key=lambda log: log.created_at, reverse=True) if measured else actual
    shows_forecast = log_type == "prediction" or not actual
    plotted = forecast if shows_forecast else actual
    weights = __to_newest_values(plotted, "weight_g")
    widths = __to_newest_values(plotted, "width_mm")
    crab_ids = sorted(weights.keys() | widths.keys(), key=lambda crab_id: to_cage_order(names.get(crab_id, str(crab_id))))
    prefix = "Forecast" if shows_forecast else "Latest"
    panels = build_crab_bar_panels(
        [names.get(crab_id, str(crab_id)) for crab_id in crab_ids],
        [weights.get(crab_id) for crab_id in crab_ids],
        [widths.get(crab_id) for crab_id in crab_ids],
        f"{prefix} weight (g)",
        f"{prefix} width (mm)",
    )
    return table, build_chart(title, table, as_table, panels=panels)


@tool(response_format="content_and_artifact")
def list_crab_logs(
    config: RunnableConfig,
    crab: str | None = None,
    batch_id: int | None = None,
    log_type: LogTypeName | None = None,
    days: int = 7,
    as_table: bool = False,
) -> tuple[str, dict | None]:
    """Crab logs (carapace width in mm, weight in g), newest first. The user sees them as a chart under your answer.
    `crab` is a crab name like A1 (crabs are named after their cage); `batch_id` is the batch number;
    `log_type` is actual (measured) or prediction (forecast); `days` is how far back to look (default 7).
    Set `as_table` only when the user asks for a table. Use it for "show A1's logs", "batch 2 this week" and reports."""
    names = load_crab_names(get_actor(config))
    crab_id = None
    if crab and (crab_id := __find_crab(names, crab)) is None:
        return UNKNOWN_CRAB.format(crab.strip().upper()), None

    days = min(max(days, 1), MAX_LOG_DAYS)
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    is_one_crab = crab_id is not None
    query = ListLogsQuery.model_validate(
        {
            "crab_id": crab_id,
            "batch_id": batch_id,
            "log_type": log_type,
            "from": since,
            # Forecast rows are dated ahead, so for several crabs they would fill the page before any measured log
            "to": None if is_one_crab or log_type else now,
            "size": settings.assistant_table_rows,
            "sort": "-created_at",
        }
    )
    with SessionFactory() as db:
        logs = LogServices(db)
        result = logs.list(query, get_actor(config))
        measured = [] if is_one_crab or log_type == "prediction" else logs.list_measured(since=since)
    if not result or not result.details:
        return "The crab logs couldn't be read right now.", None

    page = result.details
    if not page.items:
        return f"No crab logs match in the last {days} days.", None

    subject = names[crab_id] if crab_id else (f"batch {batch_id}" if batch_id else "all crabs")
    in_batch = [log for log in measured if batch_id is None or log.batch_id == batch_id]
    table, chart = build_logs_chart(
        subject, is_one_crab, names, page.items, page.total, log_type, as_table, measured=in_batch
    )
    shown = f"Showing {len(page.items)} of {page.total} logs" if page.total > len(page.items) else f"{page.total} logs"
    return with_chart_note(f"{shown}, last {days} days, newest first.\n{to_markdown(table)}", chart), chart


@tool(response_format="content_and_artifact")
def get_growth_forecast(
    config: RunnableConfig, crab: str | None = None, as_table: bool = False
) -> tuple[str, dict | None]:
    """The saved 7-day growth forecast (predicted width and weight per day) next to the measured logs,
    plus the growth model's status. The user sees it as a chart under your answer.
    `crab` is a crab name like A1; leave it out for every crab's last forecast day.
    Set `as_table` only when the user asks for a table.
    These are the only forecast numbers you may state. Never estimate or extend them yourself."""
    actor = get_actor(config)
    names = load_crab_names(actor)
    crab_id = None
    if crab and (crab_id := __find_crab(names, crab)) is None:
        return UNKNOWN_CRAB.format(crab.strip().upper()), None

    with SessionFactory() as db:
        logs = LogServices(db)
        predictions = load_coming_forecast(logs, actor, crab_id)
        measured = logs.list_measured(crab_id=crab_id, since=datetime.now(timezone.utc) - timedelta(days=30))
        status = to_model_line(ModelStatusServices(db).snapshot())

    if not predictions:
        return (
            f"{status} No forecast is saved for the coming days"
            f"{f' for {crab.strip().upper()}' if crab else ''}. "
            "An admin can run one with Forecast 7 days on the Logs page."
        ), None

    table, chart = build_forecast_chart(names[crab_id] if crab_id else None, names, measured, predictions, as_table)
    scope = "measured days, then each day ahead" if crab_id else "each crab's last forecast day"
    return with_chart_note(f"{status} Saved forecast, {scope}:\n{to_markdown(table)}", chart), chart
