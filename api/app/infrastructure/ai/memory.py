import time
from uuid import UUID

from langgraph.checkpoint.memory import InMemorySaver

from app.core import settings


class ThreadMemory:
    """Conversation memory for this API process only: LangGraph's in-memory checkpointer plus idle eviction.
    Nothing reaches PostgreSQL, so a restart forgets every chat."""

    def __init__(self, idle_minutes: int = settings.assistant_thread_idle_minutes):
        self.checkpointer = InMemorySaver()
        self.idle_seconds = idle_minutes * 60
        self._last_used: dict[str, float] = {}

    @staticmethod
    def key(user_id: UUID, thread_id: UUID) -> str:
        """The owner is part of the key, so one user can never open another's thread by sending its id."""
        return f"{user_id}:{thread_id}"

    def touch(self, key: str, now: float | None = None) -> None:
        """Marks `key` as in use and forgets every thread idle past the limit."""
        now = time.monotonic() if now is None else now
        idle = [thread for thread, used_at in self._last_used.items() if now - used_at > self.idle_seconds]
        for thread in idle:
            self.checkpointer.delete_thread(thread)
            del self._last_used[thread]
        self._last_used[key] = now

    def __contains__(self, key: str) -> bool:
        return key in self._last_used

    def __len__(self) -> int:
        return len(self._last_used)

    def __repr__(self) -> str:
        return f"ThreadMemory(threads={len(self)}, idle_seconds={self.idle_seconds})"
