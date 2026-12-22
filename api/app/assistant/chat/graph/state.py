from typing import Literal

from langgraph.graph import MessagesState

type TurnKind = Literal["question", "briefing"]


class AssistantState(MessagesState):
    """The conversation (LangGraph's `add_messages` reducer), what this turn is, and the follow-up questions
    for the latest answer."""

    kind: TurnKind
    suggestions: list[str]
