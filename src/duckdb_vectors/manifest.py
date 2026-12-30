"""The ``.duckdb-vectors.yaml`` manifest of a knowledge base.

A knowledge base is a folder of pages and the database built from them. Its
optional manifest holds the settings that every command would otherwise take as
flags. The models are strict (``extra="forbid"``), so a misspelled key fails
with its key path and the path of the file.

``load_manifest`` substitutes ``${VAR}`` references on the raw YAML tree, then
validates and resolves paths against the folder of the manifest. A variable
that is missing and has no default is kept as a placeholder and fails only when
the back-end that uses it is active (see :meth:`Manifest.attributes`).
"""

import json
import os
import re
from collections.abc import Mapping
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from duckdb_vectors.indexing import (
    DEFAULT_IGNORES,
    DEFAULT_MAX_FILE_BYTES,
    DEFAULT_SECRETS,
    DEFAULT_TEXT_EXTENSIONS,
    WalkRules,
)
from duckdb_vectors.tagging import parse_tag_fields

MANIFEST_NAME = ".duckdb-vectors.yaml"
MANIFEST_ENV = "DUCKDB_VECTORS_MANIFEST"
DEFAULT_EMBEDDINGS = "local:minishlab/potion-multilingual-128M"
GENERATION_PROVIDERS = ("bedrock", "anthropic", "openai", "fake")
SECRET_SUFFIXES = ("_api_key", "_token")
_VARIABLE = re.compile(
    r"\$\$\{|\$\{(?P<name>[A-Za-z_][A-Za-z0-9_]*)(?::-(?P<default>[^}]*))?\}"
)
_REFERENCE = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}")
REMOVED_KEYS = {
    "tags": (
        "removed: list the fields under prefix.fields (before the chunk) or "
        "suffix.fields (after it), and set the top-level bm25"
    ),
    "chunking.footnotes": (
        "removed: annotate writes the notes of each section to the notes "
        "attribute; project them with suffix.fields, such as 'notes: $.notes'"
    ),
    "chunking.note_words": (
        "removed: the notes attribute is not capped; project it with "
        "suffix.fields, such as 'notes: $.notes'"
    ),
}


class ManifestError(ValueError):
    """The manifest is missing, malformed or incomplete.

    The message names the file and, when it applies, the key path.
    """


def parse_model_spec(spec: str) -> tuple[str, str]:
    """Split a ``provider:model`` string into its two parts.

    A bare name (``hashing``, ``fake``) has an empty model. Raises
    ``ValueError`` for an empty provider.
    """
    provider, _, model = spec.partition(":")
    if not provider.strip():
        raise ValueError(f"expected 'provider:model', got {spec!r}")
    return provider.strip(), model.strip()


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EmbeddingsConfig(_Strict):
    """The ``embeddings`` section: a model and the attributes of its provider."""

    model: str = DEFAULT_EMBEDDINGS
    models_folder: str | None = None
    offline: bool = False
    huggingface_token: str | None = None
    bedrock_region: str | None = None
    bedrock_profile: str | None = None

    @field_validator("model")
    @classmethod
    def _model(cls, value: str) -> str:
        parse_model_spec(value)
        return value


class FieldsConfig(_Strict):
    """The ``prefix`` or ``suffix`` section: fields projected with each chunk."""

    fields: list[str] = []

    @field_validator("fields")
    @classmethod
    def _fields(cls, value: list[str]) -> list[str]:
        parse_tag_fields(value)
        return value


class ChunkingConfig(_Strict):
    """The ``chunking`` section: how pages are cut into chunks.

    ``max_depth`` applies to Markdown pages, ``drop_repeated_lines`` to PDF
    pages, whose running headers and footers are dropped by default.
    ``overlap_words`` is the words shared by two consecutive windows of a
    long body; 0, the default, keeps the windows disjoint and reassemblable.
    """

    max_depth: int = 3
    drop_repeated_lines: bool = True
    overlap_words: int = 0
    attachments: str = "supported"

    @field_validator("max_depth")
    @classmethod
    def _max_depth(cls, value: int) -> int:
        if not 1 <= value <= 6:
            raise ValueError("must be between 1 and 6")
        return value

    @field_validator("attachments")
    @classmethod
    def _attachments(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must be 'supported', 'off' or a '+'-separated list")
        return value.strip()

    @field_validator("overlap_words")
    @classmethod
    def _overlap_words(cls, value: int) -> int:
        # target_words is not a manifest key: every chunker keeps its 300.
        if not 0 <= value < 300:
            raise ValueError("must be between 0 and 299, less than target_words")
        return value

    def spec(self) -> str:
        """The chunker spec that cuts pages this way, for ``resolve_chunker``.

        Only the options that differ from the defaults are written, so the
        default section gives the plain ``composite`` spec.
        """
        options = []
        if self.max_depth != 3:
            options.append(f"max_depth={self.max_depth}")
        if not self.drop_repeated_lines:
            options.append("drop_repeated_lines=false")
        if self.overlap_words != 0:
            options.append(f"overlap_words={self.overlap_words}")
        if self.attachments != "supported":
            options.append(f"attachments={self.attachments}")
        return f"composite:{','.join(options)}" if options else "composite"

    def options(self) -> dict:
        """The keyword arguments of ``MarkdownChunker`` for this section.

        ``drop_repeated_lines`` is left out: it is an option of PDF pages.
        """
        return {"max_depth": self.max_depth, "overlap_words": self.overlap_words}


class IndexingConfig(_Strict):
    """The ``indexing`` section: which repository files a walk indexes.

    ``text_extensions`` adds to the MIME types the text chunker claims;
    ``ignore``, ``include`` and ``secrets`` are gitignore-style patterns,
    applied after the repository's own ``.gitignore``; those of ``ignore`` come
    after the shipped list, so ``!pattern`` drops one of its patterns;
    ``max_file_bytes`` caps the size of one file, which is never read beyond
    it; ``0`` disables the cap.
    """

    text_extensions: list[str] = list(DEFAULT_TEXT_EXTENSIONS)
    ignore: list[str] = []
    include: list[str] = []
    secrets: list[str] = list(DEFAULT_SECRETS)
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES

    @field_validator("text_extensions")
    @classmethod
    def _extensions(cls, value: list[str]) -> list[str]:
        normalized = []
        for item in value:
            suffix = item.strip().lower()
            if not suffix:
                raise ValueError("an extension cannot be blank")
            normalized.append(suffix if suffix.startswith(".") else f".{suffix}")
        return normalized

    @field_validator("max_file_bytes")
    @classmethod
    def _max_file_bytes(cls, value: int) -> int:
        if value < 0:
            raise ValueError("must be at least 0; 0 disables the cap")
        return value

    def rules(self) -> WalkRules:
        """The walk rules of this section."""
        return WalkRules(
            text_extensions=frozenset(self.text_extensions),
            ignore=(*DEFAULT_IGNORES, *self.ignore),
            include=tuple(self.include),
            secrets=tuple(self.secrets),
            max_file_bytes=self.max_file_bytes,
        )


class AnnotationConfig(_Strict):
    """The ``annotation`` section: the generation model and its provider."""

    model: str | None = None
    bedrock_region: str | None = None
    bedrock_profile: str | None = None
    anthropic_api_key: str | None = None
    anthropic_base_url: str | None = None
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    write_to: Literal["sidematter", "frontmatter"] = "sidematter"
    workers: int = 8
    max_document_chars: int | None = None

    @field_validator("model")
    @classmethod
    def _model(cls, value: str | None) -> str | None:
        if value is None:
            return value
        provider, _ = parse_model_spec(value)
        if provider not in GENERATION_PROVIDERS:
            known = ", ".join(GENERATION_PROVIDERS)
            raise ValueError(f"unknown provider {provider!r}; use one of: {known}")
        return value


class SkosConfig(_Strict):
    """The ``skos`` section: the SKOS concept scheme of the knowledge base."""

    scheme: str | None = None


class TopicsConfig(_Strict):
    """The ``topics`` section: the topic vocabulary of the knowledge base."""

    scheme: str | None = None


def _prompt_field(alias: str, description: str) -> Any:
    return Field(default=None, alias=alias, description=description)


class PromptsConfig(_Strict):
    """The ``prompts`` section: one key per prompt that a knowledge base tunes.

    A value is the text of the prompt or the path of a file that holds it,
    relative to the manifest. A prompt that is not set runs its packaged
    version. The keys name a task and its unit, in kebab case, and match
    ``PROMPTS`` in :mod:`duckdb_vectors.generation.prompts`.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    generate_section_context: str | None = _prompt_field(
        "generate-section-context",
        "Writes the context of each Markdown section and PDF page for annotate. "
        "A text holds {document} then {chunk}; any other value is a file path.",
    )
    generate_local_questions: str | None = _prompt_field(
        "generate-local-questions",
        "Writes questions from single passages for generate-questions --local. "
        "A text holds {passage} and {count}; any other value is a file path.",
    )
    generate_contextual_questions: str | None = _prompt_field(
        "generate-contextual-questions",
        "Writes questions from look-alike passages of different pages for "
        "generate-questions --contextual. A text holds {page}, {passage}, "
        "{confuser_page} and {confuser}; any other value is a file path.",
    )
    generate_footnote_questions: str | None = _prompt_field(
        "generate-footnote-questions",
        "Writes questions from a passage and the footnote it calls for "
        "generate-questions --footnote. A text holds {page}, {passage}, {label} "
        "and {note}; any other value is a file path.",
    )
    judge_passage_relevance: str | None = _prompt_field(
        "judge-passage-relevance",
        "Grades each pooled passage 0, 1 or 2 for judge-passages. A text holds "
        "{question}, {answer}, {page} and {passage}; any other value is a file "
        "path.",
    )

    @model_validator(mode="before")
    @classmethod
    def _known(cls, data: Any) -> Any:
        if isinstance(data, dict):
            known = [field.alias for field in cls.model_fields.values()]
            unknown = sorted(str(key) for key in data if key not in known)
            if unknown:
                raise ValueError(
                    f"unknown prompt {', '.join(unknown)}; the prompts are: "
                    + ", ".join(sorted(str(name) for name in known))
                )
        return data

    @field_validator(
        "generate_section_context",
        "generate_local_questions",
        "generate_contextual_questions",
        "generate_footnote_questions",
        "judge_passage_relevance",
    )
    @classmethod
    def _text(cls, value: str | None, info: ValidationInfo) -> str | None:
        from duckdb_vectors.generation.prompts import is_prompt_text, prompt_for

        if value is not None and is_prompt_text(value):
            assert info.field_name is not None
            prompt_for(str(cls.model_fields[info.field_name].alias), value)
        return value

    def value(self, key: str) -> str | None:
        """The value set for the prompt ``key``, or ``None``."""
        for name, field in type(self).model_fields.items():
            if field.alias == key:
                return getattr(self, name)
        raise KeyError(key)


class BatchConfig(_Strict):
    """The ``batch`` section: where Bedrock batch jobs read and write."""

    bedrock_bucket: str | None = None
    bedrock_role_arn: str | None = None


class McpConfig(_Strict):
    """The ``mcp`` section: what agents may do through the MCP server."""

    # Whether they may write sidematter and vocabulary files under the pages.
    write: bool = False


class MemoryConfig(_Strict):
    """The ``memory`` section: the notes that agents keep, under the pages."""

    # Where the notes are, relative to the pages.
    folder: str = "memory"
    # Whether agents may write and correct notes, without approval.
    write: bool = False

    @field_validator("folder")
    @classmethod
    def _folder(cls, value: str) -> str:
        path = PurePosixPath(value.strip().replace("\\", "/"))
        windows = PureWindowsPath(value.strip())
        outside = path.is_absolute() or windows.drive or ".." in path.parts
        if outside or not path.parts:
            raise ValueError(
                "must be a folder under the pages, such as 'memory', and not the "
                "pages themselves"
            )
        return path.as_posix()


class Manifest(_Strict):
    """The manifest of a knowledge base, schema version 1."""

    version: Literal[1] = 1
    # What agents read to choose a knowledge base among several.
    title: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    pages: str = "."
    recursive: bool = True
    database: str = "vectors.duckdb"
    work: str = ".duckdb-vectors"
    top_k: int = 20
    # How much text `get` returns by default, and the ceiling it clamps to.
    get_max_bytes: int = 65536
    get_hard_max_bytes: int = 1048576
    embeddings: EmbeddingsConfig = EmbeddingsConfig()
    prefix: FieldsConfig = FieldsConfig()
    suffix: FieldsConfig = FieldsConfig()
    bm25: bool = False
    chunking: ChunkingConfig = ChunkingConfig()
    indexing: IndexingConfig = IndexingConfig()
    annotation: AnnotationConfig = AnnotationConfig()
    skos: SkosConfig = SkosConfig()
    topics: TopicsConfig = TopicsConfig()
    mcp: McpConfig = McpConfig()
    memory: MemoryConfig | None = None
    prompts: PromptsConfig = PromptsConfig()
    batch: BatchConfig | None = None

    _path: Path | None = PrivateAttr(default=None)
    _explicit: frozenset[str] = PrivateAttr(default=frozenset())
    _unresolved: dict[str, str] = PrivateAttr(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _shorthand(cls, data: Any) -> Any:
        for key, message in _removed(data):
            raise ValueError(f"{key}: {message}")
        if isinstance(data, dict) and isinstance(data.get("embeddings"), str):
            data = {**data, "embeddings": {"model": data["embeddings"]}}
        return data

    @field_validator("title", "description", mode="before")
    @classmethod
    def _trimmed(cls, value: Any) -> Any:
        return value.strip() or None if isinstance(value, str) else value

    @field_validator("title")
    @classmethod
    def _title(cls, value: str | None) -> str | None:
        if value is not None and len(value.splitlines()) > 1:
            raise ValueError("must be one line")
        return value

    @field_validator("top_k")
    @classmethod
    def _top_k(cls, value: int) -> int:
        if value < 1:
            raise ValueError("must be at least 1")
        return value

    @property
    def path(self) -> Path | None:
        """The file that this manifest was loaded from."""
        return self._path

    @property
    def folder(self) -> Path:
        """The folder of the manifest, which every path is relative to."""
        return self._path.parent if self._path else Path.cwd()

    @property
    def vocabulary_folder(self) -> Path:
        """The folder the collection vocabulary is looked for in: the pages.

        ``.skos.ttl`` and ``.topics.yaml`` travel with the collection they
        describe, so the convention resolves against ``pages``, not against the
        manifest.
        """
        return Path(self.pages)

    @property
    def explicit(self) -> frozenset[str]:
        """The dotted key paths that the file sets, such as ``prefix.fields``."""
        return self._explicit

    def walk_rules(self) -> WalkRules:
        """The rules of ``indexing``, which spare the memory folder from its dot."""
        folder = self.memory.folder if self.memory else None
        return self.indexing.rules().model_copy(update={"memory": folder})

    def origin(self, key: str) -> str:
        """Return ``"manifest"`` when the file sets ``key``, else ``"default"``."""
        return "manifest" if key in self._explicit else "default"

    def attributes(self, section: str, spec: str | None = None) -> dict[str, str]:
        """Return the provider attributes that are active in ``section``.

        The prefix of the section model selects the provider, and only the
        attributes named ``<provider>_<attribute>`` are returned. Attributes of
        other providers are validated and ignored. ``spec`` replaces the model
        of the section, for a model overridden by a flag or the environment. A
        variable that is missing and has no default fails here, naming the
        variable and the key.
        """
        config = getattr(self, section)
        spec = spec or config.model
        if spec is None:
            return {}
        provider, _ = parse_model_spec(spec)
        prefix = f"{provider}_"
        active = {}
        for name in type(config).model_fields:
            value = getattr(config, name)
            if name.startswith(prefix) and value is not None:
                key = f"{section}.{name}"
                if key in self._unresolved:
                    raise ManifestError(
                        f"{self._path}: {key}: the environment variable "
                        f"{self._unresolved[key]} is not set"
                    )
                active[name[len(prefix) :]] = value
        return active

    def require_batch(self) -> BatchConfig | None:
        """Return the ``batch`` section, failing on an unresolved variable."""
        for key, variable in self._unresolved.items():
            if key.startswith("batch."):
                raise ManifestError(
                    f"{self._path}: {key}: the environment variable "
                    f"{variable} is not set"
                )
        return self.batch


def substitute(value: Any, env: Mapping[str, str], where: str, missing: dict) -> Any:
    """Substitute ``${VAR}`` and ``${VAR:-default}`` in every string of a tree.

    ``$${`` writes a literal ``${``, and the ``$.`` of tag specs is untouched. A
    variable that is missing and has no default stays as a placeholder, and is
    recorded in ``missing`` under the key path ``where``.
    """
    if isinstance(value, dict):
        return {
            key: substitute(item, env, f"{where}.{key}" if where else key, missing)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [
            substitute(item, env, f"{where}[{index}]", missing)
            for index, item in enumerate(value)
        ]
    if not isinstance(value, str):
        return value

    def replace(match: re.Match[str]) -> str:
        if match.group(0) == "$${":
            return "${"
        name = match.group("name")
        if name in env:
            return env[name]
        if match.group("default") is not None:
            return match.group("default")
        missing[where] = name
        return match.group(0)

    return _VARIABLE.sub(replace, value)


def _removed(tree: Any) -> list[tuple[str, str]]:
    """The removed keys that ``tree`` sets, each with its replacement."""
    if not isinstance(tree, dict):
        return []
    found = []
    for key, message in REMOVED_KEYS.items():
        head, _, tail = key.partition(".")
        value = tree.get(head) if tail else tree
        if isinstance(value, dict) and (tail or head) in value:
            found.append((key, message))
    return found


def _raw_secrets(tree: Any, where: str = "") -> None:
    """Refuse a literal in a key that ends in ``_api_key`` or ``_token``."""
    if isinstance(tree, dict):
        for key, item in tree.items():
            path = f"{where}.{key}" if where else str(key)
            if str(key).endswith(SECRET_SUFFIXES) and item is not None:
                if not (isinstance(item, str) and _REFERENCE.fullmatch(item)):
                    raise ManifestError(
                        f"{path}: accepts only a ${{VAR}} reference, "
                        "never a literal secret"
                    )
            _raw_secrets(item, path)


def _explicit_keys(tree: Any, where: str = "") -> set[str]:
    keys: set[str] = set()
    if isinstance(tree, dict):
        for key, item in tree.items():
            path = f"{where}.{key}" if where else str(key)
            keys.add(path)
            keys |= _explicit_keys(item, path)
    return keys


def _resolve_paths(manifest: Manifest, folder: Path) -> None:
    for name in ("pages", "database", "work"):
        value = Path(getattr(manifest, name)).expanduser()
        setattr(manifest, name, str((folder / value).resolve()))
    if manifest.embeddings.models_folder:
        models = Path(manifest.embeddings.models_folder).expanduser()
        manifest.embeddings.models_folder = str((folder / models).resolve())
    for section in (manifest.skos, manifest.topics):
        if section.scheme:
            scheme = Path(section.scheme).expanduser()
            section.scheme = str((folder / scheme).resolve())
    _resolve_prompts(manifest, folder)


def _resolve_prompts(manifest: Manifest, folder: Path) -> None:
    """Resolve each prompt path against ``folder`` and check the file it names."""
    from duckdb_vectors.generation.prompts import is_prompt_text, prompt_for

    prompts = manifest.prompts
    for name, field in type(prompts).model_fields.items():
        value = getattr(prompts, name)
        if value is None or is_prompt_text(value):
            continue
        path = str((folder / Path(value).expanduser()).resolve())
        try:
            prompt_for(str(field.alias), path)
        except ValueError as error:
            raise ManifestError(
                f"{manifest.path}: prompts.{field.alias}: {error}"
            ) from error
        setattr(prompts, name, path)


def find_manifest(
    flag: str | os.PathLike[str] | None = None,
    env: Mapping[str, str] | None = None,
    start: Path | None = None,
) -> Path | None:
    """Return the manifest file to use, or ``None``.

    The order is the ``flag`` (a file, or a folder that holds the manifest),
    then ``DUCKDB_VECTORS_MANIFEST``, then a walk up from ``start`` (default:
    the current folder) to the filesystem root, as git finds ``.git``.
    """
    env = os.environ if env is None else env
    for given in (flag, env.get(MANIFEST_ENV)):
        if given:
            path = Path(given).expanduser()
            path = path / MANIFEST_NAME if path.is_dir() else path
            if not path.is_file():
                raise ManifestError(f"{path}: manifest not found")
            return path.resolve()
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        candidate = folder / MANIFEST_NAME
        if candidate.is_file():
            return candidate
    return None


def _format_errors(error: ValidationError, path: Path) -> str:
    lines = []
    for item in error.errors():
        key = ".".join(str(part) for part in item["loc"]) or "(manifest)"
        lines.append(f"{path}: {key}: {item['msg']}")
    return "\n".join(lines)


def load_manifest(
    path: str | os.PathLike[str], env: Mapping[str, str] | None = None
) -> Manifest:
    """Load, substitute, validate and resolve the manifest at ``path``.

    ``path`` is a manifest file or a folder that holds one. Raises
    :class:`ManifestError` with the file path and the key path on any problem.
    """
    env = os.environ if env is None else env
    file = Path(path).expanduser()
    file = file / MANIFEST_NAME if file.is_dir() else file
    if not file.is_file():
        raise ManifestError(f"{file}: manifest not found")
    try:
        raw = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as error:
        raise ManifestError(f"{file}: not valid YAML: {error}") from error
    if not isinstance(raw, dict):
        raise ManifestError(f"{file}: the manifest must be a mapping of keys")
    try:
        _raw_secrets(raw)
    except ManifestError as error:
        raise ManifestError(f"{file}: {error}") from error
    removed = _removed(raw)
    if removed:
        raise ManifestError(
            "\n".join(f"{file}: {key}: {message}" for key, message in removed)
        )
    missing: dict[str, str] = {}
    tree = substitute(raw, env, "", missing)
    try:
        manifest = Manifest.model_validate(tree)
    except ValidationError as error:
        raise ManifestError(_format_errors(error, file)) from error
    explicit = _explicit_keys(raw)
    if isinstance(raw.get("embeddings"), str):
        explicit = (explicit - {"embeddings"}) | {"embeddings.model"}
    manifest._path = file.resolve()
    manifest._explicit = frozenset(explicit)
    manifest._unresolved = missing
    _resolve_paths(manifest, file.resolve().parent)
    return manifest


def json_schema() -> dict[str, Any]:
    """Return the JSON Schema of the manifest, for editors and ``config --schema``."""
    schema = Manifest.model_json_schema()
    embeddings = schema["properties"]["embeddings"]
    embeddings.pop("default", None)
    schema["properties"]["embeddings"] = {
        "anyOf": [{"type": "string"}, embeddings],
        "description": "A model string, or a section with a model and attributes.",
    }
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["title"] = "duckdb-vectors manifest"
    return schema


def json_schema_text() -> str:
    """Return :func:`json_schema` as indented JSON text."""
    return json.dumps(json_schema(), indent=2) + "\n"
