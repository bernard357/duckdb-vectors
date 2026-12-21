"""The example agents of ``src/``: their command line, read without running it.

Their dependencies are not installed here, so the test compares the names that
``main`` reads from ``args`` with the options that the parser declares.
"""

import re
from pathlib import Path

import pytest

SOURCES = Path(__file__).resolve().parent.parent / "src"
AGENTS = [
    path
    for path in sorted(SOURCES.glob("*/agent.py"))
    if "parse_args" in path.read_text(encoding="utf-8")
]


def test_the_agents_are_found() -> None:
    assert len(AGENTS) >= 3


@pytest.mark.parametrize("path", AGENTS, ids=lambda path: path.parent.name)
def test_every_argument_read_is_declared(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    declared = {
        name.lstrip("-").replace("-", "_")
        for name in re.findall(r'add_argument\(\s*"([^"]+)"', text)
    }
    assert set(re.findall(r"\bargs\.(\w+)", text)) <= declared


IMAGES = sorted(SOURCES.glob("*/Dockerfile"))


@pytest.mark.parametrize("path", IMAGES, ids=lambda path: path.parent.name)
def test_every_copied_path_is_in_the_build_context(path: Path) -> None:
    """The ``.dockerignore`` of the root leaves out what the examples copy."""
    rules = path.with_name("Dockerfile.dockerignore").read_text(encoding="utf-8")
    kept = [
        line[1:].removesuffix("*.md") for line in rules.splitlines() if line[:1] == "!"
    ]
    copied = re.findall(r"^COPY (?!--from)(\S+)", path.read_text("utf-8"), re.M)
    assert copied
    for source in copied:
        assert any(source.startswith(keep) for keep in kept), source
