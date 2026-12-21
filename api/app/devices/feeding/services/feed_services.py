import logging
from datetime import datetime, timezone
from uuid import UUID

from aio_pika.exceptions import AMQPError
from fastapi import Request, status
from sqlmodel import col, select
from starlette.concurrency import run_in_threadpool

from app.core import Response
from app.core.audit import (
    Actor,
    AuditServices,
    Outcome,
)
from app.core.database import SessionFactory
from app.infrastructure.messaging import (
    CRAB_FEEDER_COMMAND,
    RabbitClient,
    send_to_device,
)
from ..models import Cages
from ..schemas import CreateFeedRequest, FeedRead
from .feeder_command import FeederCommand

logger = logging.getLogger(__name__)


FEED_OUTCOMES = {
    "FEED_SENT":               (Outcome.SUCCESS, status.HTTP_202_ACCEPTED),
    "FEED_CAGE_NOT_ON_FEEDER": (Outcome.FAILURE, status.HTTP_400_BAD_REQUEST),
    "FEED_CAGE_NOT_FOUND":     (Outcome.FAILURE, status.HTTP_404_NOT_FOUND),
    "FEEDER_OFFLINE":          (Outcome.FAILURE, status.HTTP_409_CONFLICT),
    "FEED_FAILED":             (Outcome.ERROR,   status.HTTP_500_INTERNAL_SERVER_ERROR),
    "FEEDER_UNAVAILABLE":      (Outcome.ERROR,   status.HTTP_503_SERVICE_UNAVAILABLE),
}

FEED_ERRORS = {
    "FEED_CAGE_NOT_ON_FEEDER": ("cage_ids", "One or more cages aren't on the feeder"),
    "FEED_CAGE_NOT_FOUND":     ("cage_ids", "One or more cages don't exist"),
    "FEEDER_OFFLINE":          ("body", "The feeder isn't connected, so nothing was fed"),
    "FEED_FAILED":             ("server", "Unable to reach the feeder right now"),
    "FEEDER_UNAVAILABLE":      ("server", "Feeding is unavailable right now"),
}

FAILURE_MESSAGES = {code: message for code, (_, message) in FEED_ERRORS.items()}


class FeedServices:
    """Feed now: sends the chosen cages to the feeder. Async because the broker is; the DB runs in the threadpool."""

    def __init__(self, broker: RabbitClient | None, audit: AuditServices | None = None, session_factory=SessionFactory):
        self.broker = broker
        self.audit = audit or AuditServices(outcomes=FEED_OUTCOMES, errors=FEED_ERRORS)
        self.session_factory = session_factory

    async def __record(
        self,
        code: str,
        actor: Actor,
        request: Request | None,
        command: str | None = None,
        cage_names: list[str] | None = None,
    ) -> None:
        changes = {"command": command, "cage_names": cage_names} if command else None
        await run_in_threadpool(
            self.audit.record_target,
            "feed.create",
            code,
            request,
            actor,
            target_type="cage",
            target_label=command,
            changes=changes,
        )

    async def __fail(self, code: str, actor: Actor, request: Request | None, command: str | None = None) -> Response:
        await self.__record(code, actor, request, command)
        return Response(success=False, message=FAILURE_MESSAGES[code], code=code)

    def __cage_names(self, cage_ids: list[UUID]) -> list[str]:
        with self.session_factory() as db:
            return list(db.exec(select(Cages.cage_name).where(col(Cages.id).in_(cage_ids))).all())

    async def feed(self, payload: CreateFeedRequest, actor: Actor, request: Request | None = None) -> Response[FeedRead]:
        if self.broker is None:
            return await self.__fail("FEEDER_UNAVAILABLE", actor, request)

        try:
            cage_names = await run_in_threadpool(self.__cage_names, payload.cage_ids)
        except Exception:
            logger.exception("Loading the cages to feed failed")
            return await self.__fail("FEED_FAILED", actor, request)

        if len(cage_names) != len(payload.cage_ids):
            return await self.__fail("FEED_CAGE_NOT_FOUND", actor, request)
        if not all(FeederCommand.is_on_feeder(name) for name in cage_names):
            return await self.__fail("FEED_CAGE_NOT_ON_FEEDER", actor, request)

        command = FeederCommand.build(cage_names)
        try:
            is_delivered = await send_to_device(self.broker, CRAB_FEEDER_COMMAND, command)
        except (AMQPError, OSError, TimeoutError):
            logger.exception("Sending %s to the feeder failed", command)
            return await self.__fail("FEED_FAILED", actor, request, command)
        if not is_delivered:
            return await self.__fail("FEEDER_OFFLINE", actor, request, command)

        cage_names.sort(key=lambda name: (name[0], int(name[1:])))
        await self.__record("FEED_SENT", actor, request, command, cage_names)
        return Response(
            success=True,
            message="Sent to the feeder",
            code="FEED_SENT",
            details=FeedRead(command=command, cage_names=cage_names, sent_at=datetime.now(timezone.utc)),
        )
