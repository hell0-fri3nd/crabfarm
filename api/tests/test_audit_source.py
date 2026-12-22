from contextlib import contextmanager

import pytest
from starlette.requests import Request

from app.core.audit import AuditServices, Outcome


class RecordingSession:
    def __init__(self):
        self.events = []

    def add(self, event):
        self.events.append(event)

    def commit(self): ...

    def refresh(self, event): ...


def request_with(headers: dict[str, str]) -> Request:
    raw = [(name.lower().encode(), value.encode()) for name, value in headers.items()]
    scope = {"type": "http", "method": "POST", "path": "/api/v1/feeds", "headers": raw, "client": ("127.0.0.1", 1)}
    return Request({**scope, "app": object()})


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({"X-Crabfarm-Source": "assistant"}, "assistant"),
        ({"X-Crabfarm-Source": " Assistant "}, "assistant"),
        ({"X-Crabfarm-Source": "someone-else"}, None),
        ({}, None),
    ],
)
def test_only_a_known_source_is_recorded(headers, expected):
    session = RecordingSession()

    @contextmanager
    def factory():
        yield session

    AuditServices(session_factory=factory).record(
        action="feed.create", outcome=Outcome.SUCCESS, request=request_with(headers)
    )

    assert session.events[0].source == expected
