"""Agent prompts kept as versioned Markdown files that ship with the package.

Each prompt lives at ``prompts/<agent>/<name>.md``. The file's final newline is not
part of the prompt, so editors that add one do not change what the model sees.
"""

import re
from functools import cache
from pathlib import Path

PROMPTS_DIR = Path(__file__).parent
_NAME = re.compile(r"[a-z0-9][a-z0-9-]*\Z")


class PromptError(LookupError):
    """A prompt file is missing, empty or named outside the prompts folder."""


@cache
def load_prompt(agent: str, name: str) -> str:
    """Return the text of ``prompts/<agent>/<name>.md``."""
    if not (_NAME.match(agent) and _NAME.match(name)):
        raise PromptError(
            f"Invalid prompt name {agent!r}/{name!r}; use lowercase letters, digits and -."
        )
    path = PROMPTS_DIR / agent / f"{name}.md"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise PromptError(
            f"Prompt {agent}/{name} not found: expected {path}. "
            "Restore the file or reinstall the package."
        ) from None
    text = text.replace("\r\n", "\n").removesuffix("\n")
    if not text.strip():
        raise PromptError(f"Prompt {agent}/{name} is empty: {path}.")
    return text
