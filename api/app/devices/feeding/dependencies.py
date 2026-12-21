from datetime import datetime
from typing import Annotated

from fastapi import (
    Depends,
    HTTPException,
    Request,
    status,
)

from app.core import AnyRole, Provide
from app.infrastructure.streaming import StreamHub
from .services import (
    CageServices,
    FeedServices,
    FeedStreamServices,
    ScheduleServices,
)

RETRY_AFTER_SECONDS = "30"


class Feeder:
    """Feed services on the process's broker connection; `None` while the broker is off, which the service answers with 503."""

    def __call__(self, request: Request) -> FeedServices:
        return FeedServices(getattr(request.app.state, "broker", None))


class LiveFeedStream:
    """Feeder replies on the process's hub, or 503 while the broker is off or unreachable."""

    def __call__(self, request: Request) -> FeedStreamServices:
        hub: StreamHub | None = getattr(request.app.state, "hub", None)
        if hub is None or not hub.is_ready:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Live feeder replies are unavailable right now",
                headers={"Retry-After": RETRY_AFTER_SECONDS},
            )
        return FeedStreamServices(hub)


class AccessTokenExpiry:
    """When the request's access token expires, so the stream ends with it."""

    def __call__(self, actor: AnyRole) -> datetime:
        return actor.expires_at


get_feeder = Feeder()
get_feed_stream = LiveFeedStream()
get_access_token_expiry = AccessTokenExpiry()


type CageServicesDep = Annotated[CageServices, Depends(Provide(CageServices))]
type ScheduleServicesDep = Annotated[ScheduleServices, Depends(Provide(ScheduleServices))]
type FeedServicesDep = Annotated[FeedServices, Depends(get_feeder)]
type FeedStreamDep = Annotated[FeedStreamServices, Depends(get_feed_stream)]
type TokenExpiry = Annotated[datetime, Depends(get_access_token_expiry)]
