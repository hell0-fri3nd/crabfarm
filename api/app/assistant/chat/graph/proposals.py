from collections.abc import Sequence
from datetime import time

from app.devices.feeding import Cages, FeederCommand, ScheduleRead
from ..schemas import ProposalEvent

EVERY_CAGE = "ALL"
MAX_NAMED_CAGES = 3


class ProposalError(ValueError):
    """The requested action can't be offered; the message tells the model why, in the user's words."""


def to_clock(feed_time: time) -> str:
    return f"{feed_time.hour % 12 or 12}:{feed_time.minute:02d} {'AM' if feed_time.hour < 12 else 'PM'}"


def join_names(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def __cage_order(cage: Cages) -> tuple[str, int]:
    return cage.group_code, int(cage.cage_name[1:])


def __find_cage(name: str, cages: Sequence[Cages]) -> Cages:
    wanted = name.strip().upper()
    if cage := next((cage for cage in cages if cage.cage_name == wanted), None):
        return cage
    raise ProposalError(f"There's no cage {wanted}. Cages run {cages[0].cage_name} to {cages[-1].cage_name}.")


def __expand(requested: Sequence[str], cages: Sequence[Cages]) -> list[Cages]:
    on_feeder = sorted((cage for cage in cages if FeederCommand.is_on_feeder(cage.cage_name)), key=__cage_order)
    if not on_feeder:
        raise ProposalError("No cage is set up on the feeder.")

    chosen: dict[str, Cages] = {}
    for token in (item.strip().upper() for item in requested if item.strip()):
        if token == EVERY_CAGE:
            matches = on_feeder
        elif len(token) == 1:
            matches = [cage for cage in on_feeder if cage.group_code == token]
            if not matches:
                raise ProposalError(f"There's no group {token} on the feeder.")
        else:
            matches = [__find_cage(token, on_feeder)]
        chosen |= {cage.cage_name: cage for cage in matches}

    if not chosen:
        raise ProposalError("Name at least one cage, a group letter, or ALL.")
    return sorted(chosen.values(), key=__cage_order)


def __feed_label(chosen: Sequence[Cages], cages: Sequence[Cages]) -> str:
    names = [cage.cage_name for cage in chosen]
    on_feeder = [cage for cage in cages if FeederCommand.is_on_feeder(cage.cage_name)]
    if len(chosen) > 1 and len(chosen) == len(on_feeder):
        return f"all {len(chosen)} cages"

    groups = sorted({cage.group_code for cage in chosen})
    whole_groups = all(
        sum(cage.group_code == group for cage in chosen) == sum(cage.group_code == group for cage in on_feeder)
        for group in groups
    )
    if whole_groups and len(chosen) > 1:
        return f"group {groups[0]}" if len(groups) == 1 else f"groups {join_names(groups)}"
    return join_names(names) if len(names) <= MAX_NAMED_CAGES else f"{len(names)} cages"


def build_feed_proposal(requested: Sequence[str], cages: Sequence[Cages], reason: str) -> ProposalEvent:
    chosen = __expand(requested, cages)
    label = __feed_label(chosen, cages)
    names = [cage.cage_name for cage in chosen]
    portions = "one portion" if len(chosen) == 1 else "one portion in each cage"

    return ProposalEvent(
        kind="feed",
        title=f"Feed {label} now",
        detail=reason,
        confirm_title=f"Feed {label} now?",
        confirm_body=f"The feeder drops {portions} right away ({join_names(names)}). Feeding can't be undone.",
        confirm_label=f"Feed {label}",
        pending_label="Sending…",
        success_title="Feed sent",
        cage_ids=[cage.id for cage in chosen],
        cage_names=names,
    )


def build_schedule_proposal(
    name: str,
    enabled: bool,
    schedules: Sequence[ScheduleRead],
    reason: str,
) -> ProposalEvent:
    wanted = name.strip().casefold()
    schedule = next((schedule for schedule in schedules if schedule.name.casefold() == wanted), None)
    if schedule is None:
        known = join_names([schedule.name for schedule in schedules]) if schedules else "none yet"
        raise ProposalError(f"There's no schedule called {name.strip()}. The schedules are: {known}.")

    state = "on" if enabled else "off"
    if schedule.is_enabled == enabled:
        raise ProposalError(f"{schedule.name} is already {state}.")

    groups = f"group{'s' if len(schedule.group_codes) > 1 else ''} {join_names(sorted(schedule.group_codes))}"
    when = f"{to_clock(schedule.feed_time)}, {groups}"
    body = (
        f"{schedule.name} ({when}) starts feeding again at its next time."
        if enabled
        else f"{schedule.name} ({when}) stops feeding until you turn it back on in Feeding."
    )

    return ProposalEvent(
        kind="schedule_switch",
        title=f"Turn {state} {schedule.name}",
        detail=reason,
        confirm_title=f"Turn {state} {schedule.name}?",
        confirm_body=body,
        confirm_label=f"Turn {state}",
        pending_label=f"Turning {state}…",
        success_title=f"{schedule.name} turned {state}",
        schedule_id=schedule.id,
        is_enabled=enabled,
    )


def build_cage_proposal(name: str, scheduled: bool, cages: Sequence[Cages], reason: str) -> ProposalEvent:
    cage = __find_cage(name, sorted(cages, key=__cage_order))
    if cage.is_active == scheduled:
        state = "already in" if scheduled else "already left out of"
        raise ProposalError(f"{cage.cage_name} is {state} scheduled feeds.")

    title = (
        f"Put {cage.cage_name} back in scheduled feeds"
        if scheduled
        else f"Leave {cage.cage_name} out of scheduled feeds"
    )
    body = (
        f"Schedules feed {cage.cage_name} again from their next time."
        if scheduled
        else f"Schedules skip {cage.cage_name} until you turn it back on in Feeding. Feed now still works."
    )

    return ProposalEvent(
        kind="cage_switch",
        title=title,
        detail=reason,
        confirm_title=f"{title}?",
        confirm_body=body,
        confirm_label="Put it back" if scheduled else "Leave it out",
        pending_label="Saving…",
        success_title=f"{cage.cage_name} {'back in' if scheduled else 'left out of'} scheduled feeds",
        cage_id=cage.id,
        is_enabled=scheduled,
    )
