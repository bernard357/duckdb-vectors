"""The versioned prompts of the generation commands, shipped as package data.

A prompt file has a YAML front matter (name, version, inputs, what the model
sees) and two sections, ``## System`` and ``## User``. Files are read through
:mod:`importlib.resources`, so they load from an installed wheel as well as from
a clone.
"""

import json
import re
from importlib import resources
from typing import Any

import yaml
from pydantic import BaseModel

_PLACEHOLDER = re.compile(r"(?<!\{)\{([a-z_]+)\}(?!\})")


class Prompt(BaseModel):
    """One versioned prompt: front matter, a system part and a user part."""

    name: str
    version: int
    inputs: list[str]
    sees_queries: bool
    sees_tags: bool = True
    system: str
    user: str

    def placeholders(self) -> set[str]:
        """Names of the ``{placeholders}`` in the user section."""
        return set(_PLACEHOLDER.findall(self.user))

    def render(self, **values: str) -> str:
        """Fill the user section; every declared input must be given."""
        missing = set(self.inputs) - set(values)
        if missing:
            raise ValueError(f"missing inputs for {self.name}: {sorted(missing)}")
        return _PLACEHOLDER.sub(lambda m: str(values[m.group(1)]), self.user)


def prompt_names() -> list[str]:
    """The file names (``name.vN.md``) of the shipped prompts, sorted."""
    folder = resources.files("duckdb_vectors.generation") / "prompts"
    return sorted(item.name for item in folder.iterdir() if item.name.endswith(".md"))


def load_prompt(name: str, version: int = 1) -> Prompt:
    """Read ``{name}.v{version}.md`` from the package data."""
    resource = (
        resources.files("duckdb_vectors.generation")
        / "prompts"
        / f"{name}.v{version}.md"
    )
    text = resource.read_text(encoding="utf-8")
    _, front, body = text.split("---\n", 2)
    meta = yaml.safe_load(front)
    system, _, user = body.split("## System", 1)[1].partition("## User")
    return Prompt(
        name=meta["prompt"],
        version=meta["version"],
        inputs=meta["inputs"],
        sees_queries=meta["sees_queries"],
        sees_tags=meta.get("sees_tags", True),
        system=system.strip(),
        user=user.strip(),
    )


def parse_json_answer(text: str) -> Any:
    """Parse the JSON object a model answered with, tolerating code fences."""
    cleaned = text.strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end < start:
        raise ValueError(f"no JSON object in the answer: {text[:120]!r}")
    return json.loads(cleaned[start : end + 1])
