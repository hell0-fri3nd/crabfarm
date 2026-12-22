from functools import cache
from typing import Literal

from langchain_openai import ChatOpenAI
from openai import OpenAIError as ChatModelError

from app.core import settings

type ChatPurpose = Literal["agent", "briefing", "follow_ups"]

TEMPERATURES: dict[str, float] = {"agent": 0.2, "briefing": 0.2, "follow_ups": 0.6}
MAX_TOKENS: dict[str, int] = {"agent": 4000, "briefing": 600, "follow_ups": 120}
# The model thinks before it answers and the thinking counts against max_tokens, so a short reply came back empty.
# The agent keeps it (choosing tools gains from it, hence the roomy cap); the two single-shot writers go without.
REASONING_EFFORT: dict[str, str | None] = {"agent": None, "briefing": "none", "follow_ups": "none"}


class AssistantUnavailable(RuntimeError):
    """No DeepInfra key is configured, so no chat model can be built."""


@cache
def get_chat_model(purpose: ChatPurpose) -> ChatOpenAI:
    """The one place a chat model is built; switching provider or model only touches this module and Settings."""
    if not settings.deepinfra_api_key:
        raise AssistantUnavailable("DEEPINFRA_API_KEY is not set")

    return ChatOpenAI(
        base_url=settings.deepinfra_base_url,
        api_key=settings.deepinfra_api_key,
        model=settings.deepinfra_chat_model,
        temperature=TEMPERATURES[purpose],
        max_tokens=MAX_TOKENS[purpose],
        reasoning_effort=REASONING_EFFORT[purpose],
        timeout=settings.deepinfra_timeout_seconds,
        max_retries=1,
        streaming=True,
    )
