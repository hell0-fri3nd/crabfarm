from datetime import datetime, timezone

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.core import AuthUser
from app.core.database import SessionFactory
from app.devices.feeding import (
    Cages,
    CageServices,
    FeedingSummaryServices,
    ListCagesQuery,
    ListSchedulesQuery,
    ScheduleRead,
    ScheduleServices,
)
from ...schemas import ProposalEvent
from ..proposals import (
    ProposalError,
    build_cage_proposal,
    build_feed_proposal,
    build_schedule_proposal,
    join_names,
    to_clock,
)
from .shared import PAGE_LIMIT, get_actor


def __load_cages(actor: AuthUser) -> list[Cages]:
    with SessionFactory() as db:
        result = CageServices(db).list(ListCagesQuery(), actor)
    return list(result.details.items) if result and result.details else []


def __load_schedules(actor: AuthUser) -> list[ScheduleRead]:
    with SessionFactory() as db:
        result = ScheduleServices(db).list(ListSchedulesQuery(size=PAGE_LIMIT), actor)
    return list(result.details.items) if result and result.details else []


def __to_day(day_offset: int) -> str:
    return {0: "today", 1: "tomorrow"}.get(day_offset, f"in {day_offset} days")


@tool
def get_feeding_overview(config: RunnableConfig) -> str:
    """Feeding as it is set up now: every schedule (name, time, days, groups, on or off), the next feed,
    and which cages are left out of scheduled feeds. Use it before suggesting any feeding change."""
    schedules = __load_schedules(get_actor(config))
    cages = __load_cages(get_actor(config))
    with SessionFactory() as db:
        next_feed = FeedingSummaryServices(db).next_feed(datetime.now(timezone.utc))

    schedule_lines = [
        f"- {schedule.name}: {to_clock(schedule.feed_time)}, {schedule.days.value}, "
        f"groups {join_names(sorted(schedule.group_codes))}, {'on' if schedule.is_enabled else 'off'}"
        for schedule in schedules
    ] or ["- none yet"]
    left_out = [cage.cage_name for cage in cages if not cage.is_active]
    upcoming = (
        f"{next_feed.schedule_name} at {to_clock(next_feed.feed_time)} {__to_day(next_feed.day_offset)}"
        if next_feed
        else "none scheduled"
    )
    cage_lines = [f"Cages: {len(cages)} ({cages[0].cage_name} to {cages[-1].cage_name})"] if cages else []
    return "\n".join(
        [
            "Schedules:",
            *schedule_lines,
            f"Next feed: {upcoming}",
            *cage_lines,
            f"Left out of scheduled feeds: {join_names(left_out) if left_out else 'none'}",
        ]
    )


def __card_shown(proposal: ProposalEvent) -> tuple[str, dict]:
    return (
        f'A card titled "{proposal.title}" is now shown to the user with a confirm button. '
        "Nothing has changed yet. Tell them they can confirm it on the card; don't say it's done.",
        proposal.model_dump(mode="json"),
    )


@tool(response_format="content_and_artifact")
def propose_feed(config: RunnableConfig, cages: list[str], reason: str) -> tuple[str, dict | None]:
    """Offer to feed cages right now. `cages` takes cage names (A1), group letters (A) or ALL.
    `reason` is one short sentence the user reads on the card. This only shows a card the user must confirm;
    it feeds nothing. Call it once per answer, only when feeding now is what you recommend or the user asks."""
    try:
        return __card_shown(build_feed_proposal(cages, __load_cages(get_actor(config)), reason))
    except ProposalError as error:
        return str(error), None


@tool(response_format="content_and_artifact")
def propose_schedule_switch(config: RunnableConfig, schedule: str, enabled: bool, reason: str) -> tuple[str, dict | None]:
    """Offer to turn a feeding schedule on or off, by its exact name from get_feeding_overview.
    Turning one off is how a scheduled feed is skipped. `reason` is one short sentence for the card.
    This only shows a card the user must confirm; it changes nothing."""
    try:
        return __card_shown(build_schedule_proposal(schedule, enabled, __load_schedules(get_actor(config)), reason))
    except ProposalError as error:
        return str(error), None


@tool(response_format="content_and_artifact")
def propose_cage_switch(config: RunnableConfig, cage: str, scheduled: bool, reason: str) -> tuple[str, dict | None]:
    """Offer to leave one cage out of scheduled feeds (`scheduled` false) or put it back (true),
    for example while a crab molts or a cage is empty. `reason` is one short sentence for the card.
    This only shows a card the user must confirm; it changes nothing."""
    try:
        return __card_shown(build_cage_proposal(cage, scheduled, __load_cages(get_actor(config)), reason))
    except ProposalError as error:
        return str(error), None
