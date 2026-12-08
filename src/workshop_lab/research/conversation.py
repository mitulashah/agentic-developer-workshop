"""Conversation threads and user memory for the research agent.

Prior turns and memories are untrusted context for interpreting follow-up
questions and preferences. They are never evidence: every answer must still cite
evidence retrieved by a source tool in the current turn.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, Field

from .models import ResearchError, ResearchResult

MAX_CONTEXT_TURNS = 6
MAX_TURN_ANSWER = 2000
MAX_MEMORY_TEXT = 500
MAX_MEMORIES = 50
MAX_PROMPT_MEMORIES = 5
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class Turn(BaseModel):
    question: str
    answer: str
    evidence_ids: list[str] = Field(default_factory=list)
    trace_id: str = ""

    @classmethod
    def from_result(cls, result: ResearchResult) -> Turn:
        return cls(
            question=result.question,
            answer=result.answer.summary[:MAX_TURN_ANSWER],
            evidence_ids=list(result.answer.evidence_ids),
            trace_id=result.trace_id,
        )


def context_turns(turns: list[Turn]) -> list[dict]:
    """The most recent turns, in the shape sent to the model."""
    return [
        {"question": turn.question, "answer": turn.answer[:MAX_TURN_ANSWER]}
        for turn in turns[-MAX_CONTEXT_TURNS:]
    ]


def _checked_id(value: str, label: str) -> str:
    if not isinstance(value, str) or not _ID.match(value):
        raise ResearchError(f"{label} must be 1-64 letters, digits, '-' or '_'.")
    return value


class ThreadStore:
    """Local conversation threads under <state>/threads/<id>.json."""

    def __init__(self, state_dir: Path):
        self.path = Path(state_dir) / "threads"

    def load(self, thread_id: str) -> list[Turn]:
        file = self.path / f"{_checked_id(thread_id, 'Thread ID')}.json"
        if not file.is_file():
            return []
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            return [Turn.model_validate(item) for item in data["turns"]]
        except (OSError, ValueError, KeyError, TypeError):
            raise ResearchError(f"Thread {thread_id} is unreadable.") from None

    def append(self, thread_id: str, result: ResearchResult) -> list[Turn]:
        turns = [*self.load(thread_id), Turn.from_result(result)]
        self.path.mkdir(parents=True, exist_ok=True)
        (self.path / f"{thread_id}.json").write_text(
            json.dumps(
                {"thread_id": thread_id, "turns": [turn.model_dump() for turn in turns]},
                indent=2,
            ),
            encoding="utf-8",
        )
        return turns

    def list(self) -> list[dict]:
        if not self.path.is_dir():
            return []
        threads = []
        for file in sorted(self.path.glob("*.json")):
            turns = self.load(file.stem)
            threads.append(
                {
                    "thread_id": file.stem,
                    "turns": len(turns),
                    "last_question": turns[-1].question if turns else "",
                }
            )
        return threads


class MemoryStore(Protocol):
    backend: str

    def add(self, text: str) -> dict: ...

    def recall(self, query: str) -> list[str]: ...

    def list(self) -> list[dict]: ...

    def forget(self, memory_id: str | None) -> int: ...


def _checked_text(text: str) -> str:
    text = (text or "").strip()
    if not text or len(text) > MAX_MEMORY_TEXT:
        raise ResearchError(f"A memory must contain 1-{MAX_MEMORY_TEXT} characters.")
    return text


class LocalMemoryStore:
    """User preferences in <state>/memory.json, scoped by RESEARCH_MEMORY_SCOPE."""

    backend = "local"

    def __init__(self, state_dir: Path, scope: str):
        self.file = Path(state_dir) / "memory.json"
        self.scope = scope

    def _read(self) -> list[dict]:
        if not self.file.is_file():
            return []
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ResearchError("Local memory file is unreadable.") from None
        return [item for item in data.get("memories", []) if isinstance(item, dict)]

    def _write(self, items: list[dict]) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps({"memories": items}, indent=2), encoding="utf-8")

    def add(self, text: str) -> dict:
        items = self._read()
        if sum(item.get("scope") == self.scope for item in items) >= MAX_MEMORIES:
            raise ResearchError(f"Memory is limited to {MAX_MEMORIES} items per scope.")
        item = {
            "id": uuid.uuid4().hex[:12],
            "scope": self.scope,
            "text": _checked_text(text),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self._write([*items, item])
        return item

    def list(self) -> list[dict]:
        return [item for item in self._read() if item.get("scope") == self.scope]

    def recall(self, query: str) -> list[str]:
        return [item["text"] for item in self.list()][-MAX_PROMPT_MEMORIES:]

    def forget(self, memory_id: str | None) -> int:
        items = self._read()
        keep = [
            item
            for item in items
            if item.get("scope") != self.scope
            or (memory_id is not None and item.get("id") != memory_id)
        ]
        self._write(keep)
        return len(items) - len(keep)


class FoundryMemoryStore:
    """Foundry Agent Service memory store (preview) through azure-ai-projects."""

    backend = "foundry"

    def __init__(self, endpoint: str, name: str, scope: str, client=None):
        if not endpoint or not name:
            raise ResearchError(
                "RESEARCH_MEMORY=foundry requires FOUNDRY_PROJECT_ENDPOINT and "
                "RESEARCH_MEMORY_STORE; no local fallback."
            )
        self.endpoint, self.name, self.scope = endpoint, name, scope
        self._client = client

    def _stores(self):
        if self._client is None:
            try:
                from azure.ai.projects import AIProjectClient
                from azure.identity import DefaultAzureCredential
            except ImportError:
                raise ResearchError(
                    'Foundry memory requires: pip install -e ".[hosted,research]"'
                ) from None
            self._client = AIProjectClient(
                endpoint=self.endpoint, credential=DefaultAzureCredential(), allow_preview=True
            )
        return self._client.beta.memory_stores

    def _call(self, action):
        try:
            return action(self._stores())
        except ResearchError:
            raise
        except Exception as error:
            raise ResearchError(
                f"Foundry memory store call failed ({type(error).__name__}); no local fallback."
            ) from None

    @staticmethod
    def _message(text: str) -> dict:
        return {"role": "user", "content": text, "type": "message"}

    def add(self, text: str) -> dict:
        text = _checked_text(text)
        self._call(
            lambda stores: stores.begin_update_memories(
                name=self.name, scope=self.scope, items=[self._message(text)], update_delay=0
            ).result()
        )
        return {"scope": self.scope, "text": text, "backend": self.backend}

    def _search(self, query: str | None) -> list:
        from azure.ai.projects.models import MemorySearchOptions

        items = [self._message(query)] if query else None
        result = self._call(
            lambda stores: stores.search_memories(
                name=self.name,
                scope=self.scope,
                items=items,
                options=MemorySearchOptions(max_memories=MAX_PROMPT_MEMORIES),
            )
        )
        return list(getattr(result, "memories", None) or [])

    def recall(self, query: str) -> list[str]:
        return [str(memory.memory_item.content)[:MAX_MEMORY_TEXT] for memory in self._search(query)]

    def list(self) -> list[dict]:
        return [
            {
                "id": memory.memory_item.memory_id,
                "scope": self.scope,
                "text": str(memory.memory_item.content)[:MAX_MEMORY_TEXT],
            }
            for memory in self._search(None)
        ]

    def forget(self, memory_id: str | None) -> int:
        if memory_id is not None:
            raise ResearchError("Foundry memory can only forget a whole scope; use --all.")
        self._call(lambda stores: stores.delete_scope(name=self.name, scope=self.scope))
        return 1


def get_memory_store(state_dir: Path, environ=None) -> MemoryStore:
    environ = os.environ if environ is None else environ
    backend = environ.get("RESEARCH_MEMORY", "local").strip().lower() or "local"
    scope = _checked_id(
        environ.get("RESEARCH_MEMORY_SCOPE", "workshop-user").strip() or "workshop-user",
        "RESEARCH_MEMORY_SCOPE",
    )
    if backend == "local":
        return LocalMemoryStore(state_dir, scope)
    if backend == "foundry":
        return FoundryMemoryStore(
            environ.get("FOUNDRY_PROJECT_ENDPOINT", "").strip(),
            environ.get("RESEARCH_MEMORY_STORE", "").strip(),
            scope,
        )
    raise ResearchError("RESEARCH_MEMORY must be local or foundry.")


def new_thread_id() -> str:
    return uuid.uuid4().hex[:16]


async def ask_in_thread(
    question: str,
    state_dir: Path,
    thread_id: str | None = None,
    *,
    use_memory: bool = True,
) -> ResearchResult:
    """Run research with the thread's prior turns and recalled memories, then save the turn."""
    from .agent import run_research

    state_dir = Path(state_dir)
    threads = ThreadStore(state_dir)
    history = threads.load(thread_id) if thread_id else []
    memories = get_memory_store(state_dir).recall(question) if use_memory else []
    result = await run_research(question, state_dir, history=history, memories=memories)
    if thread_id:
        threads.append(thread_id, result)
    return result
