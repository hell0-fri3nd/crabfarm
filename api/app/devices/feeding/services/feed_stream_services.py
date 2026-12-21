import logging
from collections.abc import AsyncIterator
from datetime import datetime, timezone

from fastapi import Request
from pydantic import ValidationError

from app.infrastructure.messaging import CRAB_FEEDER_STATUS
from app.infrastructure.streaming import (
    HubMessage,
    StreamHub,
    event_stream,
    format_event,
)
from ..schemas import FeederStatusMessage, FeedStatusEvent

logger = logging.getLogger(__name__)

FEED_STATUS_EVENT = "feed.status"


class FeedStreamServices:
    def __init__(self, hub: StreamHub):
        self.hub = hub

    @staticmethod
    def __to_frame(message: HubMessage) -> str | None:
        if message.routing_key != CRAB_FEEDER_STATUS:
            return None
        try:
            reply = FeederStatusMessage.model_validate_json(message.body)
        except ValidationError:
            logger.warning("Dropped an invalid %s message", message.routing_key)
            return None
        if reply.status == "ONLINE":
            return None
        event = FeedStatusEvent(
            cage_name=reply.feeder or None,
            status="completed" if reply.status == "COMPLETED" else "invalid_command",
            received_at=datetime.now(timezone.utc),
        )
        return format_event(FEED_STATUS_EVENT, event.model_dump_json())

    async def stream(self, request: Request, until: datetime | None) -> AsyncIterator[str]:
        async with self.hub.subscribe(CRAB_FEEDER_STATUS) as queue:
            async for frame in event_stream(queue, request, self.__to_frame, until=until):
                yield frame
