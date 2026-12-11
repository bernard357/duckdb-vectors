"""The versioned prompts of the generation commands, and the keys that tune them.

The reference prompts live in ``fixtures/prompts``, beside the reference SQL
statements, and ship in the wheel under ``duckdb_vectors/references/prompts``.
A prompt file has a YAML front matter (name, version, inputs, what the model
sees) and two sections, ``## System`` and ``## User``.

:data:`PROMPTS` maps each key of the ``prompts`` section of the manifest to the
packaged prompt it runs by default. A knowledge base may replace any of them
with its own: see :func:`prompt_for`.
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


_PACKAGED_NAME = re.compile(r"^[a-z][a-z-]*\.v\d+\.md$")


def prompts_folder() -> Path:
    """The folder of the reference prompts.

    An installed package carries them under ``duckdb_vectors/references/prompts``.
    A checkout of the repository reads them from ``fixtures/prompts``.
    """
    packaged = resources.files("duckdb_vectors") / "references" / "prompts"
    if packaged.is_dir():
        return Path(str(packaged))
    return Path(__file__).resolve().parents[3] / "fixtures" / "prompts"


def prompt_names() -> list[str]:
    """The file names (``name.vN.md``) of the packaged prompts, sorted.

    Other files of the folder, such as the candidate prompts of a benchmark,
    are recipes to copy, not packaged prompts.
    """
    return sorted(
        item.name
        for item in prompts_folder().iterdir()
        if _PACKAGED_NAME.match(item.name)
    )


def load_prompt(name: str, version: int = 1) -> Prompt:
    """Read ``{name}.v{version}.md`` from the reference prompts."""
    path = prompts_folder() / f"{name}.v{version}.md"
    return parse_prompt(path.read_text(encoding="utf-8"))


class PromptKey(BaseModel):
    """One key of the ``prompts`` section and the packaged prompt behind it."""

    key: str
    name: str
    version: int

    @property
    def label(self) -> str:
        """``name.vN``, the label of the packaged prompt."""
        return f"{self.name}.v{self.version}"

    def file(self) -> Path:
        """The reference file of the packaged prompt."""
        return prompts_folder() / f"{self.label}.md"

    def default(self) -> Prompt:
        """The packaged prompt."""
        return load_prompt(self.name, self.version)


# Each key names a task and its unit, in kebab case. Retired versions of a
# prompt get no key: they stay packaged so their cached answers are found.
PROMPTS: dict[str, PromptKey] = {
    entry.key: entry
    for entry in (
        PromptKey(key="generate-section-context", name="contextual-header", version=1),
        PromptKey(key="generate-local-questions", name="query-local", version=2),
        PromptKey(
            key="generate-contextual-questions", name="query-contextual", version=2
        ),
        PromptKey(key="generate-footnote-questions", name="query-footnote", version=1),
        PromptKey(key="judge-passage-relevance", name="relevance-judge", version=1),
    )
}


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

    The text of a prompt holds ``{placeholders}``; a path does not.
    """
    return bool(_PLACEHOLDER.search(value))


def check_prompt(user: str, inputs: list[str]) -> None:
    """Refuse a user text that lacks one of ``inputs``, or has more.

    The ``{document}`` input is sent as a cached prefix, so it comes before the
    others; the other inputs may come in any order.
    """
    found = _PLACEHOLDER.findall(user)
    for name in inputs:
        if name not in found:
            raise ValueError(f"the prompt has no {{{name}}} placeholder")
    unknown = sorted(set(found) - set(inputs))
    if unknown:
        listed = ", ".join(f"{{{name}}}" for name in unknown)
        raise ValueError(f"the prompt has unknown placeholders: {listed}")
    if "document" in inputs:
        start = user.index("{document}")
        late = [name for name in inputs if user.index(f"{{{name}}}") < start]
        if late:
            ordered = " before ".join(f"{{{name}}}" for name in ["document", *late])
            raise ValueError(f"the prompt must place {ordered}")


def prompt_for(key: str, value: str | None) -> Prompt:
    """The prompt that the ``prompts.<key>`` value of the manifest asks for."""
    entry = PROMPTS[key]
    return custom_prompt(key, value, entry.name, entry.version)


def custom_prompt(
    name: str, value: str | None, default: str, version: int = 1
) -> Prompt:
    """The prompt that a ``prompts.<name>`` value of the manifest asks for.

    ``value`` is the text of the prompt, a path to a file that holds it, or
    ``None`` for the packaged ``default``. A text is the user message, sent with
    the system message of ``default``; a file in the packaged format (with a
    front matter) sets its own system message. A text equal to the packaged one
    is the packaged prompt, so its cached answers are kept. Raises
    ``ValueError`` for a missing file or a prompt without its placeholders.
    """
    packaged = load_prompt(default, version)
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
