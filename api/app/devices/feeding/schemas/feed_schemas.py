from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
)


def __drop_repeated_cages(value: list[UUID]) -> list[UUID]:
    return list(dict.fromkeys(value))


type CageIds = Annotated[list[UUID], Field(min_length=1, max_length=100), AfterValidator(__drop_repeated_cages)]


class CreateFeedRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"example": {"cage_ids": ["0b8f4c1e-5a43-4f43-9a8e-2d4f7d6f0a11"]}},
    )

    cage_ids: CageIds


class FeedRead(BaseModel):
    """What was sent to the feeder. Each cage confirms later as a `feed.status` event."""

    command: str
    cage_names: list[str]
    sent_at: datetime


class FeederStatusMessage(BaseModel):
    """What the feeder publishes on MQTT topic crab/feeder/status: {"command":"FEED","feeder":"A1","status":"COMPLETED"}
    per cage fed, and {"command":"PING","feeder":"","status":"ONLINE"} every 2 s as its heartbeat."""

    model_config = ConfigDict(extra="ignore")

    command: str = Field(max_length=100)
    feeder: str = Field(max_length=10)
    status: Literal["COMPLETED", "INVALID_COMMAND", "ONLINE"]


class FeedStatusEvent(BaseModel):
    """Data of every `feed.status` SSE event: the feeder fed one cage, or refused a command."""

    model_config = ConfigDict(extra="forbid")

    cage_name: str | None
    status: Literal["completed", "invalid_command"]
    received_at: datetime
