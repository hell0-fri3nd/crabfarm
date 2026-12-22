from uuid import uuid4

from app.infrastructure.ai import ThreadMemory


def test_key_separates_users_sharing_a_thread_id():
    thread_id = uuid4()
    assert ThreadMemory.key(uuid4(), thread_id) != ThreadMemory.key(uuid4(), thread_id)


def test_touch_forgets_threads_idle_past_the_limit():
    memory = ThreadMemory(idle_minutes=120)
    memory.touch("old", now=0)
    memory.touch("fresh", now=120 * 60)

    memory.touch("new", now=120 * 60 + 1)

    assert "old" not in memory
    assert "fresh" in memory
    assert "new" in memory
