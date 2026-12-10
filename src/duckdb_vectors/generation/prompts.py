"""The versioned prompts of the generation commands, shipped as package data.

A prompt file has a YAML front matter (name, version, inputs, what the model
sees) and two sections, ``## System`` and ``## User``. Files are read through
:mod:`importlib.resources`, so they load from an installed wheel as well as from
a clone.

A knowledge base may replace a packaged prompt with its own, from the
``prompts`` section of its manifest: see :func:`custom_prompt`.
"""

import hashlib
import json
import re
from importlib import resources
from pathlib import Path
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
    digest: str | None = None

    @property
    def label(self) -> str:
        """``name.vN`` for a packaged prompt, ``name@digest`` for a custom one."""
        if self.digest:
            return f"{self.name}@{self.digest}"
        return f"{self.name}.v{self.version}"

    def cache_parts(self) -> tuple[str, int | str]:
        """What identifies the prompt in the key of a cached answer.

        A packaged prompt keeps its name and version, so answers cached before
        custom prompts existed are still found; a custom one gives its digest.
        """
        return (self.name, self.digest or self.version)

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
    return parse_prompt(resource.read_text(encoding="utf-8"))


def parse_prompt(text: str) -> Prompt:
    """A prompt in the packaged format: front matter, ``## System``, ``## User``."""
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


def is_prompt_text(value: str) -> bool:
    """Whether a prompt value of the manifest is the text itself, not a path.

    The text of a prompt holds its ``{chunk}`` placeholder; a path does not.
    """
    return "{chunk}" in value


def check_prompt(user: str, inputs: list[str]) -> None:
    """Refuse a user text that lacks one of ``inputs``, in their order, or has more.

    The first input is the document, sent as a cached prefix, so it comes first.
    """
    found = _PLACEHOLDER.findall(user)
    for name in inputs:
        if name not in found:
            raise ValueError(f"the prompt has no {{{name}}} placeholder")
    unknown = sorted(set(found) - set(inputs))
    if unknown:
        listed = ", ".join(f"{{{name}}}" for name in unknown)
        raise ValueError(f"the prompt has unknown placeholders: {listed}")
    positions = [user.index(f"{{{name}}}") for name in inputs]
    if positions != sorted(positions):
        ordered = " before ".join(f"{{{name}}}" for name in inputs)
        raise ValueError(f"the prompt must place {ordered}")


def custom_prompt(name: str, value: str | None, default: str) -> Prompt:
    """The prompt that a ``prompts.<name>`` value of the manifest asks for.

    ``value`` is the text of the prompt, a path to a file that holds it, or
    ``None`` for the packaged ``default``. A text is the user message, sent with
    the system message of ``default``; a file in the packaged format (with a
    front matter) sets its own system message. A text equal to the packaged one
    is the packaged prompt, so its cached answers are kept. Raises
    ``ValueError`` for a missing file or a prompt without its placeholders.
    """
    packaged = load_prompt(default)
    if value is None:
        return packaged
    text = value
    if not is_prompt_text(value):
        path = Path(value).expanduser()
        if not path.is_file():
            raise ValueError(f"prompt file {value} not found")
        text = path.read_text(encoding="utf-8")
    system, user = packaged.system, text.strip()
    if text.startswith("---\n"):
        framed = parse_prompt(text)
        system, user = framed.system, framed.user
    check_prompt(user, packaged.inputs)
    if system == packaged.system and user == packaged.user:
        return packaged
    digest = hashlib.sha256(f"{system}\x1f{user}".encode()).hexdigest()[:12]
    return packaged.model_copy(
        update={
            "name": name,
            "version": 0,
            "system": system,
            "user": user,
            "digest": digest,
        }
    )


def parse_json_answer(text: str) -> Any:
    """Parse the JSON object a model answered with, tolerating code fences."""
    cleaned = text.strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end < start:
        raise ValueError(f"no JSON object in the answer: {text[:120]!r}")
    return json.loads(cleaned[start : end + 1])
