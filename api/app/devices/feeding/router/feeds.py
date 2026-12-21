from fastapi import (
    APIRouter,
    Depends,
    Request,
    status,
)
from fastapi.responses import StreamingResponse

from app.core import (
    AnyRole,
    ErrorResponse,
    RaiseFor,
    Response,
    ValidationErrorResponse,
    get_current_user,
)
from app.core.exceptions import AUDIT_ACTION_KEY
from ..dependencies import (
    FeedServicesDep,
    FeedStreamDep,
    TokenExpiry,
)
from ..schemas import CreateFeedRequest, FeedRead
from ..services import FEED_ERRORS, FEED_OUTCOMES

SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
RETRY_AFTER_SECONDS = "30"

router = APIRouter(prefix="/feeds", tags=["Feeding Feeds"], dependencies=[Depends(get_current_user)])

UNAUTHORIZED = {"model": ErrorResponse, "description": "Missing, invalid or expired access token"}

raise_for = RaiseFor(FEED_OUTCOMES, FEED_ERRORS, headers={"FEEDER_UNAVAILABLE": {"Retry-After": RETRY_AFTER_SECONDS}})


@router.post(
    "",
    response_model=Response[FeedRead],
    status_code=status.HTTP_202_ACCEPTED,
    openapi_extra={AUDIT_ACTION_KEY: "feed.create"},
    responses={
        status.HTTP_400_BAD_REQUEST: {"model": ValidationErrorResponse, "description": "A cage isn't on the feeder"},
        status.HTTP_401_UNAUTHORIZED: UNAUTHORIZED,
        status.HTTP_404_NOT_FOUND: {"model": ValidationErrorResponse, "description": "A cage doesn't exist"},
        status.HTTP_409_CONFLICT: {"model": ValidationErrorResponse, "description": "The feeder isn't connected; nothing was fed"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ValidationErrorResponse, "description": "Invalid cage ids"},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {"model": ErrorResponse, "description": "Unexpected error reaching the feeder"},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse, "description": "Broker off (Retry-After)"},
    },
)
async def create_feed(
    payload: CreateFeedRequest,
    request: Request,
    actor: AnyRole,
    services: FeedServicesDep,
):
    result = await services.feed(payload, actor, request)
    raise_for(result, "feed.create")
    return result


@router.get(
    "/stream",
    response_class=StreamingResponse,
    status_code=status.HTTP_200_OK,
    openapi_extra={AUDIT_ACTION_KEY: "feed.stream"},
    responses={
        status.HTTP_200_OK: {
            "content": {"text/event-stream": {}},
            "description": "SSE stream of `feed.status` events (data: FeedStatusEvent), `: ping` every 15 s",
        },
        status.HTTP_401_UNAUTHORIZED: UNAUTHORIZED,
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse, "description": "Broker off or unreachable"},
    },
)
async def stream_feed_status(
    request: Request,
    services: FeedStreamDep,
    until: TokenExpiry,
) -> StreamingResponse:
    return StreamingResponse(services.stream(request, until), media_type="text/event-stream", headers=SSE_HEADERS)
