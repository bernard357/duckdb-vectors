"""What the skills about the MCP server tell an agent.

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

DOCUMENTS = "duckdb-vectors"
MEMORY = "memory-duckdb-vectors"
SKILLS = sorted(path.parent.name for path in REPO_ROOT.glob("skills/*/SKILL.md"))
MEMORY_TOOLS = {"recall", "remember", "correct_notes", "review_memory"}


def _read(name: str) -> tuple[dict, str]:
    """The header and the text of a skill, with its lines joined."""
    text = (REPO_ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    _, header, body = text.split("---\n", 2)
    return yaml.safe_load(header), " ".join(body.split())


def _section(title: str) -> str:
    """One section of the skill of the memory."""
    _, found, rest = _read(MEMORY)[1].partition(f"## {title} ")
    assert found, title
    return re.split(r" ## ", rest)[0]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """A server with every tool: it has a folder, a memory, and may write."""
    folder = tmp_path_factory.mktemp("kb")
    manifest = folder / ".duckdb-vectors.yaml"
    manifest.write_text(
        "embeddings: hashing\nmcp:\n  write: true\nmemory:\n  write: true\n"
    )
    return build_server(Settings(manifest=manifest), pages=str(folder))


@pytest.fixture(scope="module")
def tool_names(server) -> set[str]:
    return {tool.name for tool in asyncio.run(server.list_tools())}


@pytest.fixture(scope="module")
def server_names(server) -> set[str]:
    """The tools, the prompts and the fields of the server."""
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
    return {name for name in named if "_" in name or name in MEMORY_TOOLS} - known


@pytest.mark.requirement("176-memory-skills", "FR-012")
@pytest.mark.parametrize("name", SKILLS)
def test_a_skill_says_when_to_use_it(name):
    header, _ = _read(name)
    assert header["name"] == name
    assert len(header["description"]) <= 1024
    assert "Use this" in header["description"]
    assert "Do NOT use" in header["description"]


@pytest.mark.requirement("176-memory-skills", "FR-012")
def test_the_skill_of_the_memory_is_short_and_names_its_two_moments():
    header, text = _read(MEMORY)
    assert len(text.split()) <= 650
    assert "without being asked" in header["description"]
    assert "tidy" in header["description"]


@pytest.mark.requirement("176-memory-skills", "FR-014")
def test_the_skill_of_the_memory_is_one_text_for_any_agent():
    files = [path.name for path in (REPO_ROOT / "skills" / MEMORY).rglob("*")]
    assert files == ["SKILL.md"]
    assert "MCP" in _read(MEMORY)[0]["description"]


@pytest.mark.requirement("176-memory-skills", "FR-013")
def test_the_skill_says_what_to_do_without_a_memory():
    _, text = _read(MEMORY)
    assert "memory: write: true" in text
    assert "`.duckdb-vectors.yaml`" in text
    assert "write no file instead" in text


@pytest.mark.requirement("176-memory-skills", "FR-016")
@pytest.mark.parametrize("name", SKILLS)
def test_a_skill_names_what_the_server_has(name, server_names):
    assert _unknown(_read(name)[1], server_names) == set()


@pytest.mark.requirement("176-memory-skills", "FR-016")
def test_each_tool_of_the_server_is_in_the_skill_that_covers_it(tool_names):
    assert MEMORY_TOOLS <= tool_names
    covered = {MEMORY: MEMORY_TOOLS, DOCUMENTS: tool_names - MEMORY_TOOLS}
    for skill, tools in covered.items():
        named = set(re.findall(r"`(\w+)`", _read(skill)[1]))
        assert tools - named == set(), skill


@pytest.mark.requirement("176-memory-skills", "FR-016")
def test_a_renamed_tool_is_found(server_names):
    renamed = {"remember", "review_memory"}
    text = "Call `remember`, then `review_memory`."
    assert _unknown(text, server_names) == set()
    assert _unknown(text, server_names - renamed) == renamed


@pytest.mark.requirement("176-memory-skills", "FR-015")
def test_the_skill_of_the_documents_recalls_the_notes_too():
    _, text = _read(DOCUMENTS)
    assert "`recall`" in text
    assert "duckdb-vectors --manifest /abs/path/to/kb mcp" in text


@pytest.mark.requirement("176-memory-skills", "FR-017")
def test_the_documentation_lists_every_skill():
    pages = REPO_ROOT / "documentation"
    listed = (pages / "agents-reference.md").read_text(encoding="utf-8")
    for skill in (REPO_ROOT / "skills").glob("*/SKILL.md"):
        assert f"| `{skill.parent.name}` |" in listed
    guide = (pages / "setup-agent-memory-procedure.md").read_text(encoding="utf-8")
    source = "bernard357/duckdb-vectors"
    by_gh = f"gh skill install {source} {MEMORY} --agent"
    by_npx = f"npx skills add {source}/skills --skill {MEMORY} --agent"
    assert 0 < guide.find(by_gh) < guide.find(by_npx)


@pytest.mark.requirement("176-memory-skills", "FR-001")
def test_notes_are_kept_during_the_work_without_a_request():
    text = _section("Keep what matters during the work")
    assert text.index("`recall`") < text.index("`remember`")
    assert "supersedes" in text


@pytest.mark.requirement("176-memory-skills", "FR-002")
@pytest.mark.parametrize(
    "kept", ["decision", "its reason", "correct", "preference", "failure", "costly"]
)
def test_what_deserves_a_note(kept):
    text = _section("Keep what matters during the work")
    assert kept in text.partition("Leave out:")[0]


@pytest.mark.requirement("176-memory-skills", "FR-003")
@pytest.mark.parametrize(
    "left_out", ["documents or the code already say", "only today", "not to keep"]
)
def test_what_does_not_deserve_a_note(left_out):
    text = _section("Keep what matters during the work")
    leave = text.partition("Leave out:")[2]
    assert left_out in leave
    assert "No note is a good result" in leave


@pytest.mark.requirement("176-memory-skills", "FR-004")
def test_a_secret_is_never_kept():
    _, text = _read(MEMORY)
    assert "Never write a secret" in text
    assert "without it" in text


@pytest.mark.requirement("176-memory-skills", "FR-005")
def test_a_way_of_doing_that_was_read_needs_the_person():
    _, text = _read(MEMORY)
    assert re.search(r"document or a web page.{0,80}ask the person", text)


@pytest.mark.requirement("176-memory-skills", "FR-006")
def test_the_person_is_told_in_one_line():
    _, text = _read(MEMORY)
    assert "in one line" in text
    assert "Do not stop the work" in text


@pytest.mark.requirement("176-memory-skills", "FR-007")
def test_one_place_is_enough():
    _, text = _read(MEMORY)
    assert "a memory of your own" in text


@pytest.mark.requirement("176-memory-skills", "FR-011")
def test_the_form_of_a_note_is_left_to_the_server():
    text = _read(MEMORY)[1]
    assert "definitions of the tools" in text
    assert "`tidy_memory`" in text
    assert "keywords" not in text


@pytest.mark.requirement("176-memory-skills", "FR-008")
def test_the_memory_is_reviewed_repaired_then_reviewed_again():
    text = _section("Tidy the notes on request")
    order = ["`review_memory`", "`recall`", "`correct_notes`", "`review_memory` again"]
    places = [text.index(step) for step in order]
    assert places == sorted(places)


@pytest.mark.requirement("176-memory-skills", "FR-009")
def test_the_person_reads_the_changed_files_before_a_commit():
    _, text = _read(MEMORY)
    assert "files that changed" in text
    assert "Do not commit" in text
    assert "not under git" in text


@pytest.mark.requirement("176-memory-skills", "FR-010")
def test_a_doubt_changes_nothing():
    _, text = _read(MEMORY)
    assert "change nothing and ask the person" in text
    assert "not an order" in text
