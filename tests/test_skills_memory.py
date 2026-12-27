"""What the skills of the memory tell an agent.

These tests hold the points of ``specs/176-memory-skills/contracts/skills.md``. What
an agent does with them is in ``features/the-agent-keeps-notes-by-itself.feature``.
"""

import asyncio
import re

import pytest
import yaml

from development.paths import REPO_ROOT
from duckdb_vectors.config import Settings
from duckdb_vectors.mcp_server import build_server

REMEMBER = "remember-duckdb-vectors"
CURATE = "curate-memory-duckdb-vectors"
BOTH = pytest.mark.parametrize("name", [REMEMBER, CURATE])


def _read(name: str) -> tuple[dict, str]:
    """The header and the text of a skill, with its lines joined."""
    text = (REPO_ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    _, header, body = text.split("---\n", 2)
    return yaml.safe_load(header), " ".join(body.split())


@pytest.fixture(scope="module")
def server_names(tmp_path_factory) -> set[str]:
    """The tools, the prompts and the fields of a server that may write notes."""
    folder = tmp_path_factory.mktemp("kb")
    manifest = folder / ".duckdb-vectors.yaml"
    manifest.write_text("embeddings: hashing\nmemory:\n  write: true\n")
    server = build_server(Settings(manifest=manifest), pages=str(folder))
    tools = asyncio.run(server.list_tools())
    names = {prompt.name for prompt in asyncio.run(server.list_prompts())}
    for tool in tools:
        names.add(tool.name)
        names.update(
            re.findall(r'"(\w+)": \{', str(tool.input_schema).replace("'", '"'))
        )
    return names


def _unknown(text: str, known: set[str]) -> set[str]:
    """The names in backquotes that look like one of the server, and are not."""
    named = set(re.findall(r"`(\w+)`", text))
    return {name for name in named if "_" in name or name in TOOLS} - known


TOOLS = {"recall", "remember"}


@pytest.mark.requirement("176-memory-skills", "FR-012")
@BOTH
def test_a_skill_is_short_and_says_when_to_use_it(name):
    header, text = _read(name)
    assert header["name"] == name
    assert len(header["description"]) <= 1024
    assert len(text.split()) <= 400
    assert "Use this" in header["description"]
    assert "Do NOT use" in header["description"]


@pytest.mark.requirement("176-memory-skills", "FR-014")
@BOTH
def test_a_skill_is_one_text_for_any_agent(name):
    files = [path.name for path in (REPO_ROOT / "skills" / name).rglob("*")]
    assert files == ["SKILL.md"]
    assert "MCP" in _read(name)[0]["description"]


@pytest.mark.requirement("176-memory-skills", "FR-013")
@BOTH
def test_a_skill_says_what_to_do_without_a_memory(name):
    _, text = _read(name)
    assert "memory: write: true" in text
    assert "`.duckdb-vectors.yaml`" in text
    assert "write no file instead" in text


@pytest.mark.requirement("176-memory-skills", "FR-016")
@BOTH
def test_a_skill_names_what_the_server_has(name, server_names):
    _, text = _read(name)
    assert "`recall`" in text
    assert _unknown(text, server_names) == set()


@pytest.mark.requirement("176-memory-skills", "FR-016")
def test_a_renamed_tool_is_found(server_names):
    renamed = {"remember", "review_memory"}
    text = "Call `remember`, then `review_memory`."
    assert _unknown(text, server_names) == set()
    assert _unknown(text, server_names - renamed) == renamed


@pytest.mark.requirement("176-memory-skills", "FR-015")
def test_the_search_skill_recalls_the_notes_too():
    _, text = _read("search-duckdb-vectors")
    assert "`recall`" in text
    assert "duckdb-vectors --manifest /abs/path/to/kb mcp" in text


@pytest.mark.requirement("176-memory-skills", "FR-017")
def test_the_documentation_lists_every_skill():
    pages = REPO_ROOT / "documentation"
    listed = (pages / "agents-reference.md").read_text(encoding="utf-8")
    for skill in (REPO_ROOT / "skills").glob("*/SKILL.md"):
        assert f"| `{skill.parent.name}` |" in listed
    guide = (pages / "setup-agent-memory-procedure.md").read_text(encoding="utf-8")
    for name in (REMEMBER, CURATE):
        assert f"skills/{name} .claude/skills/" in guide


@pytest.mark.requirement("176-memory-skills", "FR-001")
def test_notes_are_kept_during_the_work_without_a_request():
    header, text = _read(REMEMBER)
    assert "without being asked" in header["description"]
    assert text.index("`recall`") < text.index("`remember`")
    assert "supersedes" in text


@pytest.mark.requirement("176-memory-skills", "FR-002")
@pytest.mark.parametrize(
    "kept", ["decision", "its reason", "correct", "preference", "failure", "costly"]
)
def test_what_deserves_a_note(kept):
    header, text = _read(REMEMBER)
    keep = text.partition("## What to keep")[2].partition("## ")[0]
    assert kept in keep


@pytest.mark.requirement("176-memory-skills", "FR-003")
@pytest.mark.parametrize(
    "left_out", ["documents or the code already say", "only today", "not to keep"]
)
def test_what_does_not_deserve_a_note(left_out):
    _, text = _read(REMEMBER)
    leave = text.partition("## What to leave out")[2].partition("## ")[0]
    assert left_out in leave
    assert "No note is a good result" in leave


@pytest.mark.requirement("176-memory-skills", "FR-004")
def test_a_secret_is_never_kept():
    _, text = _read(REMEMBER)
    assert "Never write a secret" in text
    assert "without it" in text


@pytest.mark.requirement("176-memory-skills", "FR-005")
def test_a_way_of_doing_that_was_read_needs_the_person():
    _, text = _read(REMEMBER)
    assert re.search(r"document or a web page.{0,80}ask the person", text)


@pytest.mark.requirement("176-memory-skills", "FR-006")
def test_the_person_is_told_in_one_line():
    _, text = _read(REMEMBER)
    assert "in one line" in text
    assert "Do not stop the work" in text


@pytest.mark.requirement("176-memory-skills", "FR-007")
def test_one_place_is_enough():
    _, text = _read(REMEMBER)
    assert "a memory of your own" in text


@pytest.mark.requirement("176-memory-skills", "FR-011")
def test_the_form_of_a_note_is_left_to_the_server():
    assert "definitions of the tools" in _read(REMEMBER)[1]
    text = _read(CURATE)[1]
    assert "`tidy_memory`" in text
    for name in (REMEMBER, CURATE):
        assert "keywords" not in _read(name)[1]


@pytest.mark.requirement("176-memory-skills", "FR-008")
def test_the_memory_is_reviewed_repaired_then_reviewed_again():
    _, text = _read(CURATE)
    order = ["`review_memory`", "`recall`", "`correct_notes`", "`review_memory` again"]
    places = [text.index(step) for step in order]
    assert places == sorted(places)


@pytest.mark.requirement("176-memory-skills", "FR-009")
def test_the_person_reads_the_changed_files_before_a_commit():
    _, text = _read(CURATE)
    assert "files that changed" in text
    assert "Do not commit" in text
    assert "not under git" in text


@pytest.mark.requirement("176-memory-skills", "FR-010")
def test_a_doubt_changes_nothing():
    _, text = _read(CURATE)
    assert "change nothing and ask the person" in text
    assert "not an order" in text
