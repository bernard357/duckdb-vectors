"""The commands that the pages give to install the skills of ``skills/``.

A person has a recent ``gh``, a recent Node, or neither: the page that owns the
skills covers the three cases, and each command names a skill that exists.
"""

import re
import shlex

import pytest

from development.paths import REPO_ROOT

REPOSITORY = "bernard357/duckdb-vectors"
SKILLS = {path.parent.name for path in REPO_ROOT.glob("skills/*/SKILL.md")}
PAGES = [
    REPO_ROOT / "README.md",
    *sorted((REPO_ROOT / "documentation").glob("*.md")),
    *sorted(REPO_ROOT.glob("skills/*/SKILL.md")),
]
INSTALL = re.compile(r"(?:gh skill install|npx skills add) [^\n`#|]+")
# The options that take a value, so that the value is not read as a skill.
VALUED = {"--agent", "--dir", "--pin", "--scope", "--skill"}


def _commands(text: str) -> list[str]:
    """The install commands of a page that name this repository."""
    return [found for found in INSTALL.findall(text) if REPOSITORY in found]


def _problem(command: str) -> str | None:
    """What is wrong with one install command, or nothing."""
    tool, _, _, *words = shlex.split(command)
    options: dict[str, str] = {}
    names: list[str] = []
    while words:
        word = words.pop(0)
        if word in VALUED:
            options[word] = words.pop(0) if words else ""
        elif word.startswith("-"):
            options[word] = ""
        else:
            names.append(word)
    source, *skills = names
    if source != (REPOSITORY if tool == "gh" else f"{REPOSITORY}/skills"):
        return f"source {source}"
    if tool == "npx":
        skills = [options.get("--skill", "")]
    if not {"--agent", "--dir"} & options.keys():
        return "no agent"
    if "--all" in options or skills == ["*"]:
        return None
    skills = [skill.partition("@")[0] for skill in skills]
    if len(skills) != 1 or skills[0] not in SKILLS:
        return f"skill {skills}"
    return None


@pytest.mark.parametrize("path", PAGES, ids=lambda path: path.parent.name + path.stem)
def test_each_install_command_names_a_skill_and_an_agent(path):
    commands = _commands(path.read_text(encoding="utf-8"))
    assert {c: _problem(c) for c in commands if _problem(c)} == {}


@pytest.mark.parametrize(
    ("command", "problem"),
    [
        (f"gh skill install {REPOSITORY} duckdb-vectors --agent codex", None),
        (f"gh skill install {REPOSITORY} --all --dir bundle/skills", None),
        (f"npx skills add {REPOSITORY}/skills --skill '*' --agent codex", None),
        (f"gh skill install {REPOSITORY} duckdb-vectors", "no agent"),
        (
            f"gh skill install {REPOSITORY} search-duckdb-vectors --agent codex",
            "skill ['search-duckdb-vectors']",
        ),
        (
            f"npx skills add {REPOSITORY} --skill duckdb-vectors --agent codex",
            f"source {REPOSITORY}",
        ),
        (f"npx skills add {REPOSITORY}/skills --agent codex", "skill ['']"),
    ],
)
def test_a_wrong_install_command_is_found(command, problem):
    assert _problem(command) == problem


def test_the_owner_page_covers_each_tool_and_neither():
    text = (REPO_ROOT / "documentation" / "agents-reference.md").read_text(
        encoding="utf-8"
    )
    tools = [shlex.split(command)[0] for command in _commands(text)]
    assert {"gh", "npx"} <= set(tools)
    assert tools.index("gh") < tools.index("npx")
    for needed in ("2.90.0", "22.20", "neither", "`main`", "releases/latest"):
        assert needed in text


def test_the_readme_gives_the_version_of_gh():
    text = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert _commands(text)
    assert "2.90.0" in text
    assert "agents-reference#skills" in text
