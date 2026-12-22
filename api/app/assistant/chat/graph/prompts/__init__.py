from pathlib import Path

PROMPTS_FOLDER = Path(__file__).parent


def load_prompt(name: str, **values: str) -> str:
    """Read on every call, so an edited prompt applies to the next message without a restart."""
    text = (PROMPTS_FOLDER / f"{name}.md").read_text(encoding="utf-8").strip()
    for key, value in values.items():
        text = text.replace(f"{{{key}}}", value)
    return text


__all__ = ["load_prompt"]
