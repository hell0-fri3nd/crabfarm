from fastapi import (
    APIRouter,
    Depends,
    status,
)
from fastapi.responses import StreamingResponse

from app.core import (
    AnyRole,
    ErrorResponse,
    ValidationErrorResponse,
    get_current_user,
)
from app.core.exceptions import AUDIT_ACTION_KEY
from .dependencies import AssistantChatDep, limit_chat
from .schemas import ChatRequest

SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}

router = APIRouter(prefix="/assistant", tags=["Assistant"], dependencies=[Depends(get_current_user)])


@router.post(
    "/chat",
    response_class=StreamingResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(limit_chat)],
    openapi_extra={AUDIT_ACTION_KEY: "assistant.chat"},
    responses={
        status.HTTP_200_OK: {
            "content": {"text/event-stream": {}},
            "description": (
                "SSE reply: `thread` first, then `tool`, `token`, `proposal` and `suggestions` as they happen, "
                "ending with `done` or `error`"
            ),
        },
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Missing, invalid or expired token"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ValidationErrorResponse, "description": "Empty or too long message"},
        status.HTTP_429_TOO_MANY_REQUESTS: {"model": ErrorResponse, "description": "Too many questions in a minute"},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorResponse, "description": "No DeepInfra key configured"},
    },
)
async def chat(payload: ChatRequest, actor: AnyRole, services: AssistantChatDep) -> StreamingResponse:
    return StreamingResponse(services.stream(payload, actor), media_type="text/event-stream", headers=SSE_HEADERS)
