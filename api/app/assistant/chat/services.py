import logging
from collections.abc import AsyncIterator
from uuid import uuid4

from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    HumanMessage,
    ToolMessage,
)
from langgraph.errors import GraphRecursionError
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel, ValidationError

from app.core import AuthUser, settings
from app.devices.registry import DeviceLastSeen
from app.devices.water_sensors import LatestWaterReading
from app.infrastructure.ai import ChatModelError, ThreadMemory
from app.infrastructure.streaming import format_event
from .graph import (
    AGENT,
    BRIEFING,
    CHART_TOOL_NAMES,
    FOLLOW_UPS,
    TOOLS_NODE,
    FarmSnapshots,
    SnapshotError,
    to_tool_label,
)
from .schemas import (
    ChartEvent,
    ChatRequest,
    DoneEvent,
    ErrorEvent,
    ProposalEvent,
    SuggestionsEvent,
    ThreadEvent,
    TokenEvent,
    ToolEvent,
)

logger = logging.getLogger(__name__)

MODEL_FAILED = "The assistant's model didn't answer. Try again in a moment."
TOO_MANY_STEPS = "That took too many steps to work out. Ask about one thing at a time."
CHAT_FAILED = "Something went wrong while answering. Try again."
FARM_DATA_UNREADABLE = "The farm's data couldn't be read just now. Try again in a moment."
NOTHING_WRITTEN = "The assistant didn't write an answer. Try again."

BRIEFING_QUESTION = "What should I do on the farm today?"
SNAPSHOT_TOOL = "get_farm_snapshot"
ANSWERING_NODES = frozenset({AGENT, BRIEFING})


class AssistantChatServices:
    """Runs one turn (a question, or the opening briefing) through the graph and turns what it does
    into the chat's SSE events."""

    def __init__(
        self,
        graph: CompiledStateGraph,
        memory: ThreadMemory,
        latest_water: LatestWaterReading | None = None,
        snapshots: FarmSnapshots | None = None,
        device_last_seen: DeviceLastSeen | None = None,
    ):
        self.graph = graph
        self.memory = memory
        self.latest_water = latest_water
        self.snapshots = snapshots or FarmSnapshots(latest_water)
        self.device_last_seen = device_last_seen

    @staticmethod
    def __frame(name: str, event: BaseModel) -> str:
        return format_event(name, event.model_dump_json(exclude_none=True))

    @classmethod
    def __tool_frames(cls, reply: AIMessage) -> list[str]:
        return [
            cls.__frame("tool", ToolEvent(name=call["name"], label=label))
            for call in reply.tool_calls
            if (label := to_tool_label(call["name"], call["args"]))
        ]

    @classmethod
    def __artifact_frames(cls, results: list) -> list[str]:
        """A chart tool's artifact is the data to draw; a propose tool's is the card to confirm."""
        frames = []
        for result in results:
            if not isinstance(result, ToolMessage) or not result.artifact:
                continue
            name, schema = ("chart", ChartEvent) if result.name in CHART_TOOL_NAMES else ("proposal", ProposalEvent)
            try:
                frames.append(cls.__frame(name, schema.model_validate(result.artifact)))
            except ValidationError:
                logger.warning("Dropped an invalid %s from %s", name, result.name)
        return frames

    @classmethod
    def __update_frames(cls, update: dict) -> list[str]:
        if AGENT in update:
            return cls.__tool_frames(update[AGENT]["messages"][-1])
        if TOOLS_NODE in update:
            return cls.__artifact_frames(update[TOOLS_NODE]["messages"])
        if questions := (update.get(FOLLOW_UPS) or {}).get("suggestions"):
            return [cls.__frame("suggestions", SuggestionsEvent(questions=questions))]
        return []

    async def stream(self, payload: ChatRequest, actor: AuthUser) -> AsyncIterator[str]:
        thread_id = payload.thread_id or uuid4()
        key = self.memory.key(actor.id, thread_id)
        self.memory.touch(key)
        yield self.__frame("thread", ThreadEvent(thread_id=thread_id))

        config = {
            "configurable": {
                "thread_id": key,
                "actor": actor,
                "latest_water": self.latest_water,
                "snapshots": self.snapshots,
                "device_last_seen": self.device_last_seen,
            },
            # Each tool round is two steps (agent, tools); the rest covers the first call and the follow-ups
            "recursion_limit": settings.assistant_max_tool_rounds * 2 + 3,
        }
        is_briefing = payload.kind == "briefing"
        if is_briefing:
            # The briefing node reads the snapshot without a tool call, so the source is announced here
            yield self.__frame("tool", ToolEvent(name=SNAPSHOT_TOOL, label=to_tool_label(SNAPSHOT_TOOL, {})))

        has_answer = False
        try:
            async for mode, chunk in self.graph.astream(
                # A briefing is stored as this question, so the thread still starts with a user turn
                {"messages": [HumanMessage(BRIEFING_QUESTION if is_briefing else payload.message)], "kind": payload.kind},
                config,
                stream_mode=["messages", "updates"],
            ):
                if mode == "updates":
                    for frame in self.__update_frames(chunk):
                        has_answer = has_answer or frame.startswith("event: proposal")
                        yield frame
                    continue

                message, metadata = chunk
                is_answer_text = isinstance(message, AIMessageChunk) and metadata.get("langgraph_node") in ANSWERING_NODES
                if is_answer_text and (content := message.text):
                    has_answer = True
                    yield self.__frame("token", TokenEvent(content=content))

            if has_answer:
                yield self.__frame("done", DoneEvent())
            else:
                # A model that runs out of output room before its first word returns nothing at all
                logger.warning("Thread %s ended without an answer", thread_id)
                yield self.__frame("error", ErrorEvent(detail=NOTHING_WRITTEN))

        except GraphRecursionError:
            yield self.__frame("error", ErrorEvent(detail=TOO_MANY_STEPS))
        except SnapshotError:
            yield self.__frame("error", ErrorEvent(detail=FARM_DATA_UNREADABLE))
        except ChatModelError:
            logger.exception("The chat model failed for thread %s", thread_id)
            yield self.__frame("error", ErrorEvent(detail=MODEL_FAILED))
        except Exception:
            logger.exception("Assistant chat failed for thread %s", thread_id)
            yield self.__frame("error", ErrorEvent(detail=CHAT_FAILED))
