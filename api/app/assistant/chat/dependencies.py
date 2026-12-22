from typing import Annotated

from fastapi import (
    Depends,
    HTTPException,
    Request,
    status,
)

from app.core import AnyRole, settings
from app.core.security.rate_limit import RateLimit
from .services import AssistantChatServices

RETRY_AFTER_SECONDS = "300"


class AssistantChat:
    """Chat services on the graph compiled at startup, or 503 while no DeepInfra key is configured."""

    def __call__(self, request: Request) -> AssistantChatServices:
        graph = getattr(request.app.state, "assistant_graph", None)
        if graph is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="The assistant isn't set up yet",
                headers={"Retry-After": RETRY_AFTER_SECONDS},
            )
        return AssistantChatServices(
            graph,
            request.app.state.assistant_memory,
            getattr(request.app.state, "latest_water", None),
            getattr(request.app.state, "assistant_snapshots", None),
            getattr(request.app.state, "device_last_seen", None),
        )


class ChatRateLimit:
    """Limits questions per signed-in user, since a whole farm can share one IP address."""

    def __init__(self):
        self._limit = RateLimit(
            "assistant.chat",
            limit=settings.assistant_rate_limit,
            window_seconds=settings.assistant_rate_limit_window_seconds,
            detail="You're asking quickly. Wait a few seconds and try again.",
        )

    def __call__(self, actor: AnyRole) -> None:
        self._limit.hit(str(actor.id))


get_assistant_chat = AssistantChat()
limit_chat = ChatRateLimit()

type AssistantChatDep = Annotated[AssistantChatServices, Depends(get_assistant_chat)]
