"""Prompt templates stored as Markdown files, loaded at runtime."""

from functools import cache
from importlib.resources import files


@cache
def load_prompt(name: str) -> str:
    """Return the text of `<name>.md` from this package."""
    return files(__package__).joinpath(f"{name}.md").read_text(encoding="utf-8").strip()


def system_prompt(task: str) -> str:
    """Shared base rules followed by the task-specific prompt."""
    return f"{load_prompt('system_base')}\n\n{load_prompt(task)}"
