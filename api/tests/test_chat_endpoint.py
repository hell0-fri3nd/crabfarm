import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.assistant.chat import build_graph
from app.assistant.chat.dependencies import limit_chat
from app.core import AuthUser, Role, get_current_user, settings
from app.infrastructure.ai import ThreadMemory
from app.main import app
from tests.test_chat_stream import StubSnapshots, use_models

CHAT_URL = f"{settings.api_prefix}/assistant/chat"


@pytest.fixture
def client():
    """No lifespan: the broker, YOLO and the graph stay off unless a test sets them."""
    user = AuthUser(id=uuid4(), role=Role.STAFF, expires_at=datetime.now(timezone.utc) + timedelta(minutes=15))
    app.dependency_overrides[get_current_user] = lambda: user
    limit_chat._limit._hits.clear()
    app.state.assistant_graph = None
    yield TestClient(app)
    app.dependency_overrides.clear()
    app.state.assistant_graph = None


@pytest.fixture
def ready(client, monkeypatch):
    use_models(
        monkeypatch,
        [AIMessage("Keep salinity near 18 ppt.")] * 30,
        follow_up_replies=("How is oxygen?",) * 30,
        briefing_replies=("Check the aerator first.",),
    )
    app.state.assistant_memory = ThreadMemory()
    app.state.assistant_snapshots = StubSnapshots()
    app.state.assistant_graph = build_graph(app.state.assistant_memory.checkpointer)
    return client


def test_without_a_key_the_chat_answers_503(client):
    response = client.post(CHAT_URL, json={"message": "Hello", "thread_id": None})

    assert response.status_code == 503
    assert response.json()["detail"] == "The assistant isn't set up yet"
    assert response.headers["Retry-After"]


def test_without_a_token_the_chat_answers_401():
    assert TestClient(app).post(CHAT_URL, json={"message": "Hello"}).status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        {"message": "   "},
        {"message": "x" * 2001},
        {"message": "Hello", "thread_id": "not-a-uuid"},
        {"message": "Hello", "extra": True},
        {},
        {"kind": "question"},
        {"kind": "briefing", "message": "Hello"},
        {"kind": "report"},
    ],
)
def test_bad_input_is_rejected_before_the_stream_opens(ready, body):
    assert ready.post(CHAT_URL, json=body).status_code == 422


def test_a_question_streams_an_sse_reply(ready):
    response = ready.post(CHAT_URL, json={"message": "What salinity is best?"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = [line.removeprefix("event: ") for line in response.text.splitlines() if line.startswith("event: ")]
    assert events[0] == "thread"
    assert events[-1] == "done"
    assert "token" in events and "suggestions" in events


def test_a_briefing_needs_no_message(ready):
    response = ready.post(CHAT_URL, json={"kind": "briefing", "thread_id": None})

    assert response.status_code == 200
    frames = [block.split("\n") for block in response.text.strip().split("\n\n")]
    tokens = [json.loads(data.removeprefix("data: "))["content"] for event, data in frames if event == "event: token"]
    assert "".join(tokens) == "Check the aerator first."


def test_the_thread_id_sent_is_the_one_returned(ready):
    thread_id = str(uuid4())

    response = ready.post(CHAT_URL, json={"message": "Hello", "thread_id": thread_id})

    assert f'"thread_id":"{thread_id}"' in response.text


def test_questions_past_the_limit_get_429_with_retry_after(ready):
    for _ in range(settings.assistant_rate_limit):
        assert ready.post(CHAT_URL, json={"message": "Hello"}).status_code == 200

    response = ready.post(CHAT_URL, json={"message": "Hello"})

    assert response.status_code == 429
    assert response.json()["detail"] == "You're asking quickly. Wait a few seconds and try again."
    assert int(response.headers["Retry-After"]) >= 1
