import asyncio
import logging

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
)
from langchain_core.runnables import RunnableConfig

from app.infrastructure.ai import ChatModelError, get_chat_model
from ..prompts import load_prompt
from ..state import AssistantState
from ..tools import SnapshotError

logger = logging.getLogger(__name__)

MAX_QUESTIONS = 3
MAX_QUESTION_CHARS = 80
LIST_MARKERS = "-•*0123456789.) \"'“”"


def to_questions(text: str) -> list[str]:
    """One question per line; models add bullets and numbers however they are told not to."""
    lines = (line.strip().lstrip(LIST_MARKERS).rstrip("\"'”").strip() for line in text.splitlines())
    questions = [line for line in lines if line.endswith("?") and len(line) <= MAX_QUESTION_CHARS]
    return list(dict.fromkeys(questions))[:MAX_QUESTIONS]


async def __read_standing_out(config: RunnableConfig) -> str:
    """What stands out on the farm now, so a suggestion can point at it. Empty when the farm's data can't be read."""
    configurable = config["configurable"]
    try:
        snapshot = await asyncio.to_thread(configurable["snapshots"].get, configurable["actor"])
    except SnapshotError:
        return ""
    return f"\n\nWhat stands out on the farm right now:\n{snapshot.standing_out}"


async def follow_ups(state: AssistantState, config: RunnableConfig) -> dict:
    """Suggests what to ask next. The answer is already complete, so a failure here only means no suggestions."""
    question = next((m for m in reversed(state["messages"]) if isinstance(m, HumanMessage)), None)
    answer = state["messages"][-1]
    if question is None or not isinstance(answer, AIMessage) or not answer.text:
        return {"suggestions": []}

    standing_out = await __read_standing_out(config)
    try:
        reply = await get_chat_model("follow_ups").ainvoke(
            [
                SystemMessage(load_prompt("follow_ups")),
                HumanMessage(f"Question: {question.text}\n\nAnswer: {answer.text}{standing_out}"),
            ],
            config,
        )
    except ChatModelError:
        logger.warning("Follow-up suggestions failed; the answer was still sent", exc_info=True)
        return {"suggestions": []}

    return {"suggestions": to_questions(reply.text)}
