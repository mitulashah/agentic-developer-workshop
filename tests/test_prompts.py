import pytest

from workshop_lab import prompts
from workshop_lab.prompts import PromptError, load_prompt


@pytest.fixture
def prompt_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(prompts, "PROMPTS_DIR", tmp_path)
    load_prompt.cache_clear()
    yield tmp_path
    load_prompt.cache_clear()


def test_loader_drops_only_the_final_newline(prompt_dir):
    (prompt_dir / "demo").mkdir()
    (prompt_dir / "demo" / "instructions.md").write_bytes(b"Line one.\r\nLine two.\r\n\r\n")
    assert load_prompt("demo", "instructions") == "Line one.\nLine two.\n"


def test_missing_prompt_names_the_expected_file(prompt_dir):
    with pytest.raises(PromptError, match=r"Prompt demo/missing not found: expected .*missing\.md"):
        load_prompt("demo", "missing")


@pytest.mark.parametrize(("agent", "name"), [("..", "secret"), ("research", "../x"), ("A", "b")])
def test_prompt_names_cannot_leave_the_prompts_folder(prompt_dir, agent, name):
    with pytest.raises(PromptError, match="Invalid prompt name"):
        load_prompt(agent, name)


def test_every_shipped_prompt_loads():
    files = sorted(prompts.PROMPTS_DIR.glob("*/*.md"))
    assert {path.parent.name for path in files} == {"research", "contracts", "finance"}
    for path in files:
        assert load_prompt(path.parent.name, path.stem).strip()
