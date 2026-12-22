from datetime import datetime, timezone

from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    SystemMessage,
    ToolMessage,
    trim_messages,
)
from langchain_core.runnables import RunnableConfig

from app.core import settings
from app.infrastructure.ai import get_chat_model
from ..prompts import load_prompt
from ..state import AssistantState
from ..tools import TOOLS, to_farm_clock


def __without_unanswered_calls(messages: list[AnyMessage]) -> list[AnyMessage]:
    """A reply stopped mid-way leaves tool calls without results, which the provider rejects on the next turn."""
    answered = {message.tool_call_id for message in messages if isinstance(message, ToolMessage)}

    def is_unanswered(message: AnyMessage) -> bool:
        return isinstance(message, AIMessage) and any(call["id"] not in answered for call in message.tool_calls)

    orphaned = {call["id"] for message in messages if is_unanswered(message) for call in message.tool_calls}
    return [
        message
        for message in messages
        if not is_unanswered(message)
        and not (isinstance(message, ToolMessage) and message.tool_call_id in orphaned)
    ]


def __system_message(config: RunnableConfig) -> SystemMessage:
    role = config["configurable"]["actor"].role.value
    return SystemMessage(load_prompt("agent", now=to_farm_clock(datetime.now(timezone.utc)), role=role))


async def agent(state: AssistantState, config: RunnableConfig) -> dict:
    """Answers, or asks for the tools it needs first."""
    history = trim_messages(
        __without_unanswered_calls(state["messages"]),
        strategy="last",
        token_counter=len,
        max_tokens=settings.assistant_history_messages,
        start_on="human",
    )
    model = get_chat_model("agent").bind_tools(TOOLS)
    reply = await model.ainvoke([__system_message(config), *history], config)
    return {"messages": [reply], "suggestions": []}
