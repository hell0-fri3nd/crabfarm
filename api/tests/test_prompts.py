from app.assistant.chat.graph.prompts import load_prompt


def test_agent_prompt_fills_in_the_clock_and_role():
    prompt = load_prompt("agent", now="Tuesday, December 22, 2026, 8:05 AM", role="owner")

    assert "Now it is Tuesday, December 22, 2026, 8:05 AM on the farm's clock." in prompt
    assert "The user's role is owner." in prompt
    assert "{now}" not in prompt and "{role}" not in prompt


def test_agent_prompt_sends_device_questions_to_the_device_tool():
    prompt = load_prompt("agent", now="Tuesday, December 22, 2026, 8:05 AM", role="owner")

    assert "get_device_status" in prompt
    assert "crab scale" in prompt


def test_follow_ups_prompt_loads():
    assert load_prompt("follow_ups").startswith("You suggest what a mud crab farmer might ask next")


def test_agent_prompt_leaves_tables_to_the_chart_card():
    prompt = load_prompt("agent", now="Tuesday, December 22, 2026, 8:05 AM", role="owner")

    assert "as_table" in prompt
    assert "return a Markdown table" not in prompt
