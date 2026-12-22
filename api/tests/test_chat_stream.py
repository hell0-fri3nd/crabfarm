import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    HumanMessage,
    ToolMessage,
)
from langchain_core.outputs import ChatGenerationChunk

from app.assistant.chat import AssistantChatServices, ChatRequest, build_graph
from app.assistant.chat.graph import FarmSnapshot, SnapshotError
from app.assistant.chat.graph.nodes import to_questions
from app.core import AuthUser, Role
from app.devices.registry import DeviceLastSeen
from app.infrastructure.ai import ChatModelError, ThreadMemory
from app.infrastructure.messaging import CRAB_FEEDER_STATUS
from app.infrastructure.streaming import HubMessage


# The package re-exports the node functions under the same names, so the modules come from sys.modules
agent_node = sys.modules["app.assistant.chat.graph.nodes.agent"]
briefing_node = sys.modules["app.assistant.chat.graph.nodes.briefing"]
follow_ups_node = sys.modules["app.assistant.chat.graph.nodes.follow_ups"]

SNAPSHOT = FarmSnapshot(
    built_at=datetime(2026, 12, 22, 2, 0, tzinfo=timezone.utc),
    water="Live reading at Dec 22, 10:00 AM:\n- oxygen: 4.4 mg/L (danger; normal 4.9–12.1)",
    growth="- A3 (batch 2): 101 mm, 298 g on Dec 21; -0.4 mm, -12 g since Dec 10 (5 logged days)",
    highlights=("oxygen is 4.4 mg/L (danger; normal 4.9–12.1).", "A3 lost 12 g since Dec 10 (310 g to 298 g)."),
)


class StubSnapshots:
    """Stands in for FarmSnapshots, so no test needs the database."""

    def __init__(self, error: Exception | None = None):
        self.error = error

    def get(self, actor, now=None) -> FarmSnapshot:
        if self.error:
            raise self.error
        return SNAPSHOT


class FakeChatModel(GenericFakeChatModel):
    seen: list = []

    def bind_tools(self, tools, **kwargs):
        return self

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(messages)
        # The stock fake streams text only, so a reply that is just tool calls would stream nothing
        reply = next(self.messages)
        if not reply.tool_calls and not reply.content:
            yield ChatGenerationChunk(message=AIMessageChunk(content=""))
            return
        if not reply.tool_calls:
            self.messages = iter([reply, *self.messages])
            yield from super()._stream(messages, stop=stop, run_manager=run_manager, **kwargs)
            return

        calls = [
            {"name": call["name"], "args": json.dumps(call["args"]), "id": call["id"], "index": index}
            for index, call in enumerate(reply.tool_calls)
        ]
        chunk = ChatGenerationChunk(message=AIMessageChunk(content="", tool_call_chunks=calls))
        if run_manager:
            run_manager.on_llm_new_token("", chunk=chunk)
        yield chunk


def actor() -> AuthUser:
    return AuthUser(id=uuid4(), role=Role.STAFF, expires_at=datetime.now(timezone.utc) + timedelta(minutes=15))


def use_models(
    monkeypatch,
    agent_replies,
    follow_up_replies=("What should I check tonight?\nHow is oxygen?",),
    briefing_replies=(),
):
    models = {
        "agent": FakeChatModel(messages=iter(agent_replies), seen=[]),
        "briefing": FakeChatModel(messages=iter([AIMessage(text) for text in briefing_replies]), seen=[]),
        "follow_ups": FakeChatModel(messages=iter([AIMessage(text) for text in follow_up_replies]), seen=[]),
    }
    for module in (agent_node, briefing_node, follow_ups_node):
        monkeypatch.setattr(module, "get_chat_model", lambda purpose: models[purpose])
    return models


def services(snapshots: StubSnapshots | None = None) -> AssistantChatServices:
    memory = ThreadMemory()
    return AssistantChatServices(build_graph(memory.checkpointer), memory, snapshots=snapshots or StubSnapshots())


def collect(stream) -> list[tuple[str, dict]]:
    async def run():
        return [frame async for frame in stream]

    events = []
    for frame in asyncio.run(run()):
        name, data = frame.strip().split("\n")
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


def test_a_plain_answer_streams_thread_tokens_suggestions_then_done(monkeypatch):
    use_models(monkeypatch, [AIMessage("Mud crabs do best at 15 to 25 ppt.")])

    events = collect(services().stream(ChatRequest(message="What salinity is best?"), actor()))
    names = [name for name, _ in events]

    assert names[0] == "thread"
    assert names[-1] == "done"
    assert "".join(data["content"] for name, data in events if name == "token") == "Mud crabs do best at 15 to 25 ppt."
    assert ("suggestions", {"questions": ["What should I check tonight?", "How is oxygen?"]}) in events
    assert "tool" not in names


def test_a_tool_call_is_announced_and_its_result_reaches_the_model(monkeypatch):
    call = {"name": "get_water_thresholds", "args": {}, "id": "call-1", "type": "tool_call"}
    use_models(monkeypatch, [AIMessage("", tool_calls=[call]), AIMessage("Ammonia is normal below 1.")])

    events = collect(services().stream(ChatRequest(message="What are the safe ranges?"), actor()))

    assert ("tool", {"name": "get_water_thresholds", "label": "Water safe ranges"}) in events
    assert [name for name, _ in events][-1] == "done"


def test_device_status_is_announced_and_read_from_live_tracking(monkeypatch):
    device_tools = sys.modules["app.assistant.chat.graph.tools.device_tools"]
    monkeypatch.setattr(device_tools.DevicePresenceServices, "last_changes", lambda self: {})
    last_seen = DeviceLastSeen(hub=None, started_at=datetime.now(timezone.utc) - timedelta(hours=1))
    heartbeat = json.dumps({"command": "PING", "feeder": "", "status": "ONLINE"}).encode()
    last_seen.offer(HubMessage(routing_key=CRAB_FEEDER_STATUS, body=heartbeat))
    memory = ThreadMemory()
    chat = AssistantChatServices(
        build_graph(memory.checkpointer), memory, snapshots=StubSnapshots(), device_last_seen=last_seen
    )
    call = {"name": "get_device_status", "args": {}, "id": "call-1", "type": "tool_call"}
    models = use_models(monkeypatch, [AIMessage("", tool_calls=[call]), AIMessage("The crab scale is not connected.")])

    events = collect(chat.stream(ChatRequest(message="Which devices are connected?"), actor()))

    assert ("tool", {"name": "get_device_status", "label": "Devices · connection"}) in events
    tool_result = models["agent"].seen[1][-1]
    assert "- Feeder: connected" in tool_result.text
    assert "- Crab scale: not connected" in tool_result.text
    assert [name for name, _ in events][-1] == "done"


def test_a_briefing_is_written_from_the_farm_snapshot(monkeypatch):
    models = use_models(monkeypatch, [], briefing_replies=("Oxygen is low at 4.4 mg/L. Check the aerator first.",))
    chat = services()
    user = actor()

    events = collect(chat.stream(ChatRequest(kind="briefing"), user))
    names = [name for name, _ in events]

    assert names[:2] == ["thread", "tool"]
    assert events[1] == ("tool", {"name": "get_farm_snapshot", "label": "Water, crab logs and forecast"})
    assert "".join(data["content"] for name, data in events if name == "token") == (
        "Oxygen is low at 4.4 mg/L. Check the aerator first."
    )
    assert "suggestions" in names and names[-1] == "done"

    asked = models["briefing"].seen[0][-1].text
    assert "oxygen: 4.4 mg/L" in asked and "A3 (batch 2)" in asked and "A3 lost 12 g" in asked


def test_a_briefing_stays_in_the_thread_for_the_next_question(monkeypatch):
    models = use_models(
        monkeypatch,
        [AIMessage("Because oxygen fell overnight.")],
        follow_up_replies=("", ""),
        briefing_replies=("Check the aerator first.",),
    )
    chat = services()
    user = actor()
    thread_id = uuid4()

    collect(chat.stream(ChatRequest(kind="briefing", thread_id=thread_id), user))
    collect(chat.stream(ChatRequest(message="Why the aerator?", thread_id=thread_id), user))

    history = [message.text for message in models["agent"].seen[0][1:]]
    assert history == ["What should I do on the farm today?", "Check the aerator first.", "Why the aerator?"]


def test_a_briefing_without_farm_data_ends_with_a_plain_error(monkeypatch):
    use_models(monkeypatch, [], briefing_replies=("unused",))
    chat = services(StubSnapshots(error=SnapshotError("database is down")))

    events = collect(chat.stream(ChatRequest(kind="briefing"), actor()))

    assert events[-1] == ("error", {"detail": "The farm's data couldn't be read just now. Try again in a moment."})


def test_a_turn_that_writes_nothing_ends_with_an_error_instead_of_done(monkeypatch):
    use_models(monkeypatch, [], briefing_replies=("",))

    events = collect(services().stream(ChatRequest(kind="briefing"), actor()))

    assert events[-1] == ("error", {"detail": "The assistant didn't write an answer. Try again."})
    assert "done" not in [name for name, _ in events]


def test_follow_ups_are_told_what_stands_out_on_the_farm(monkeypatch):
    models = use_models(monkeypatch, [AIMessage("Mud crabs do best at 15 to 25 ppt.")])

    collect(services().stream(ChatRequest(message="What salinity is best?"), actor()))

    asked = models["follow_ups"].seen[0][-1].text
    assert "What stands out on the farm right now:" in asked
    assert "- A3 lost 12 g since Dec 10 (310 g to 298 g)." in asked


def test_follow_ups_still_come_when_the_farm_data_cannot_be_read(monkeypatch):
    use_models(monkeypatch, [AIMessage("Mud crabs do best at 15 to 25 ppt.")])
    chat = services(StubSnapshots(error=SnapshotError("database is down")))

    events = collect(chat.stream(ChatRequest(message="What salinity is best?"), actor()))

    assert ("suggestions", {"questions": ["What should I check tonight?", "How is oxygen?"]}) in events
    assert events[-1][0] == "done"


def test_the_same_thread_id_is_a_separate_conversation_per_user(monkeypatch):
    use_models(monkeypatch, [AIMessage("First."), AIMessage("Second.")], follow_up_replies=("", ""))
    chat = services()
    thread_id = uuid4()
    first, second = actor(), actor()

    collect(chat.stream(ChatRequest(message="Remember the word crab.", thread_id=thread_id), first))
    collect(chat.stream(ChatRequest(message="What word?", thread_id=thread_id), second))

    def history(user: AuthUser) -> list:
        config = {"configurable": {"thread_id": chat.memory.key(user.id, thread_id)}}
        return chat.graph.get_state(config).values["messages"]

    assert [m.text for m in history(first) if isinstance(m, HumanMessage)] == ["Remember the word crab."]
    assert [m.text for m in history(second) if isinstance(m, HumanMessage)] == ["What word?"]


def test_a_model_failure_ends_with_a_plain_error_event(monkeypatch):
    class BrokenModel(FakeChatModel):
        async def _agenerate(self, *args, **kwargs):
            raise ChatModelError("upstream said no, key sk-secret")

        def _stream(self, *args, **kwargs):
            raise ChatModelError("upstream said no, key sk-secret")

    monkeypatch.setattr(agent_node, "get_chat_model", lambda purpose: BrokenModel(messages=iter([])))

    events = collect(services().stream(ChatRequest(message="Hello"), actor()))

    assert events[0][0] == "thread"
    assert events[-1] == ("error", {"detail": "The assistant's model didn't answer. Try again in a moment."})


def test_tool_calls_left_unanswered_by_a_stopped_reply_are_dropped():
    unanswered = AIMessage("", tool_calls=[{"name": "get_current_water", "args": {}, "id": "lost", "type": "tool_call"}])
    answered = AIMessage("", tool_calls=[{"name": "get_current_water", "args": {}, "id": "kept", "type": "tool_call"}])
    messages = [
        HumanMessage("How's the water?"),
        unanswered,
        HumanMessage("Hello?"),
        answered,
        ToolMessage("All normal", tool_call_id="kept"),
    ]

    cleaned = agent_node.__dict__["__without_unanswered_calls"](messages)

    assert unanswered not in cleaned
    assert cleaned == [messages[0], messages[2], answered, messages[4]]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1. How is oxygen?\n2) What about pH?", ["How is oxygen?", "What about pH?"]),
        ("- \"Should I skip the feed?\"\n- Should I skip the feed?", ["Should I skip the feed?"]),
        ("Here are some ideas\nA?\nB?\nC?\nD?", ["A?", "B?", "C?"]),
        ("", []),
    ],
)
def test_follow_up_lines_are_cleaned_and_capped(text, expected):
    assert to_questions(text) == expected


def use_water_now(monkeypatch) -> None:
    water_tools = sys.modules["app.assistant.chat.graph.tools.water_tools"]
    water = water_tools.WaterNow(
        is_live=True,
        measured_at=datetime(2026, 12, 22, 2, 0, tzinfo=timezone.utc),
        sensors=(
            water_tools.SensorNow(water_tools.WaterSensorName.OXYGEN, 4.4, "danger"),
            water_tools.SensorNow(water_tools.WaterSensorName.PH, 8.0, "normal"),
        ),
    )
    monkeypatch.setattr(water_tools, "read_water_now", lambda actor, latest: water)


def test_a_chart_tool_sends_its_chart_before_the_answer(monkeypatch):
    use_water_now(monkeypatch)
    call = {"name": "get_current_water", "args": {}, "id": "call-1", "type": "tool_call"}
    use_models(monkeypatch, [AIMessage("", tool_calls=[call]), AIMessage("Oxygen is low at 4.4 mg/L.")])

    events = collect(services().stream(ChatRequest(message="How is the water?"), actor()))
    names = [name for name, _ in events]
    charts = [data for name, data in events if name == "chart"]

    assert len(charts) == 1
    assert (charts[0]["kind"], charts[0]["view"], charts[0]["title"]) == ("meters", "chart", "Water now")
    assert [meter["sensor"] for meter in charts[0]["meters"]] == ["oxygen", "ph"]
    assert names.index("chart") < names.index("token")
    assert names[-1] == "done"


def test_the_model_is_told_the_user_sees_a_chart(monkeypatch):
    use_water_now(monkeypatch)
    call = {"name": "get_current_water", "args": {"as_table": True}, "id": "call-1", "type": "tool_call"}
    models = use_models(monkeypatch, [AIMessage("", tool_calls=[call]), AIMessage("Oxygen is low.")])

    events = collect(services().stream(ChatRequest(message="Show the water as a table"), actor()))

    tool_result = models["agent"].seen[1][-1]
    assert isinstance(tool_result, ToolMessage)
    assert "oxygen: 4.4 mg/L (danger" in tool_result.text
    assert "Don't repeat the rows and don't write a table" in tool_result.text
    assert next(data for name, data in events if name == "chart")["view"] == "table"


def test_an_invalid_chart_is_dropped_and_the_answer_still_ends(monkeypatch):
    use_water_now(monkeypatch)
    water_tools = sys.modules["app.assistant.chat.graph.tools.water_tools"]
    monkeypatch.setattr(water_tools, "build_water_now_chart", lambda water, thresholds, as_table: {"kind": "series"})
    call = {"name": "get_current_water", "args": {}, "id": "call-1", "type": "tool_call"}
    use_models(monkeypatch, [AIMessage("", tool_calls=[call]), AIMessage("Oxygen is low at 4.4 mg/L.")])

    events = collect(services().stream(ChatRequest(message="How is the water?"), actor()))
    names = [name for name, _ in events]

    assert "chart" not in names and "proposal" not in names
    assert names[-1] == "done"
