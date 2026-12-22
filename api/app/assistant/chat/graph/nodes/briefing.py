import asyncio
from datetime import datetime, timezone

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from app.infrastructure.ai import get_chat_model
from ..prompts import load_prompt
from ..state import AssistantState
from ..tools import to_farm_clock


async def briefing(state: AssistantState, config: RunnableConfig) -> dict:
    """Opens a chat with today's recommendations. The node reads the farm snapshot itself, so the water,
    the crab logs and the forecast are always in front of the model instead of left to its choice of tools."""
    actor = config["configurable"]["actor"]
    # The services are sync, so the read leaves the event loop
    snapshot = await asyncio.to_thread(config["configurable"]["snapshots"].get, actor)
    prompt = load_prompt("briefing", now=to_farm_clock(datetime.now(timezone.utc)), role=actor.role.value)
    reply = await get_chat_model("briefing").ainvoke(
        [SystemMessage(prompt), HumanMessage(f"{state['messages'][-1].text}\n\n{snapshot}")],
        config,
    )
    return {"messages": [reply], "suggestions": []}
