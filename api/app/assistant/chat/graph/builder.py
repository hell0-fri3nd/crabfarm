from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from .nodes import agent, briefing, follow_ups
from .state import AssistantState
from .tools import TOOLS

AGENT = "agent"
BRIEFING = "briefing"
TOOLS_NODE = "tools"
FOLLOW_UPS = "follow_ups"


def to_first_node(state: AssistantState) -> str:
    """The request says which turn this is; no model decides it."""
    return BRIEFING if state.get("kind") == "briefing" else AGENT


def build_graph(checkpointer: BaseCheckpointSaver) -> CompiledStateGraph:
    """A question runs agent ⇄ tools until the agent answers; a briefing is written from one farm snapshot.
    Both end with follow_ups. Compiled once at startup."""
    builder = StateGraph(AssistantState)
    builder.add_node(AGENT, agent)
    builder.add_node(BRIEFING, briefing)
    builder.add_node(TOOLS_NODE, ToolNode(TOOLS))
    builder.add_node(FOLLOW_UPS, follow_ups)

    builder.add_conditional_edges(START, to_first_node, [AGENT, BRIEFING])
    builder.add_conditional_edges(AGENT, tools_condition, {"tools": TOOLS_NODE, END: FOLLOW_UPS})
    builder.add_edge(TOOLS_NODE, AGENT)
    builder.add_edge(BRIEFING, FOLLOW_UPS)
    builder.add_edge(FOLLOW_UPS, END)

    return builder.compile(checkpointer=checkpointer)
