from datetime import datetime, time, timezone
from uuid import uuid4

import pytest

from app.assistant.chat.graph.proposals import (
    ProposalError,
    build_cage_proposal,
    build_feed_proposal,
    build_schedule_proposal,
)
from app.devices.feeding import Cages, ScheduleDays, ScheduleRead

CAGES = [
    Cages(id=uuid4(), group_code=group, cage_name=f"{group}{number}", is_active=True)
    for group in "ABCDE"
    for number in range(1, 6)
]
NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)
MORNING = ScheduleRead(
    id=uuid4(), name="Morning feed", feed_time=time(6, 0), days=ScheduleDays.EVERY_DAY,
    group_codes=["A", "B"], is_enabled=True, user_id=uuid4(), created_at=NOW, updated_at=NOW,
)


def test_feed_proposal_merges_repeats_and_names_the_cages():
    proposal = build_feed_proposal(["a1", "A2", "A1"], CAGES, "Both missed the evening feed.")

    assert proposal.kind == "feed"
    assert proposal.cage_names == ["A1", "A2"]
    assert proposal.cage_ids == [CAGES[0].id, CAGES[1].id]
    assert proposal.title == "Feed A1 and A2 now"
    assert proposal.confirm_title == "Feed A1 and A2 now?"
    assert "can't be undone" in proposal.confirm_body
    assert proposal.detail == "Both missed the evening feed."


def test_feed_proposal_expands_a_group_and_all():
    assert build_feed_proposal(["B"], CAGES, "").cage_names == ["B1", "B2", "B3", "B4", "B5"]
    assert build_feed_proposal(["B"], CAGES, "").title == "Feed group B now"
    assert len(build_feed_proposal(["all"], CAGES, "").cage_names) == 25
    assert build_feed_proposal(["all"], CAGES, "").title == "Feed all 25 cages now"


def test_feed_proposal_rejects_an_unknown_cage():
    with pytest.raises(ProposalError, match="There's no cage Z9"):
        build_feed_proposal(["A1", "Z9"], CAGES, "")


def test_feed_proposal_needs_at_least_one_cage():
    with pytest.raises(ProposalError):
        build_feed_proposal([], CAGES, "")


def test_schedule_proposal_says_what_stops():
    proposal = build_schedule_proposal("morning FEED", False, [MORNING], "Ammonia is high.")

    assert proposal.kind == "schedule_switch"
    assert proposal.schedule_id == MORNING.id
    assert proposal.is_enabled is False
    assert proposal.title == "Turn off Morning feed"
    assert "6:00 AM" in proposal.confirm_body
    assert "A and B" in proposal.confirm_body


def test_schedule_proposal_rejects_no_change_and_unknown_names():
    with pytest.raises(ProposalError, match="already on"):
        build_schedule_proposal("Morning feed", True, [MORNING], "")
    with pytest.raises(ProposalError, match="Morning feed"):
        build_schedule_proposal("Night feed", False, [MORNING], "")


def test_cage_proposal_switches_scheduled_feeding():
    proposal = build_cage_proposal("c4", False, CAGES, "The crab is molting.")

    assert proposal.kind == "cage_switch"
    assert proposal.cage_id == next(cage.id for cage in CAGES if cage.cage_name == "C4")
    assert proposal.is_enabled is False
    assert proposal.title == "Leave C4 out of scheduled feeds"

    with pytest.raises(ProposalError, match="already"):
        build_cage_proposal("C4", True, CAGES, "")
