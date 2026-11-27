"""Shared helpers of the knowledge-base curation scripts (``scripts/kb_*.py``).

The curation scripts call a language model once, upstream of the package, on a
folder of Markdown pages: never at chunking or indexing time. This module holds
what they share: the versioned prompts in ``fixtures/prompts/``, the Bedrock
client with usage and cost accounting, a content-addressed answer cache, the
front matter editor, and the chunking of a folder exactly as the package does.
"""

import hashlib
import json
import re
import threading
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel

from development.paths import PROMPTS
from duckdb_vectors.chunkers.pdf import PdfChunker
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.chunkers.sidematter import read_sidematter, sidematter_path
from duckdb_vectors.models import Chunk

# Front matter key of the values the curation scripts derive: page tags at
# ``retrieval.<field>`` and section contexts at ``sections.<path>.retrieval``.
# They serve retrieval, in the embedding and the keyword index alike. Before
# #66 the key was ``llm``; the scripts migrate the fields they wrote there.
NAMESPACE = "retrieval"
LEGACY_NAMESPACE = "llm"
# Top-level front matter key holding the CRC of the page body at tagging time.
CRC_KEY = "crc"
DEFAULT_MODEL = "eu.anthropic.claude-haiku-4-5-20251001-v1:0"
DEFAULT_REGION = "eu-central-1"
# USD per million tokens for Claude Haiku 4.5 on Bedrock: input, output, cache
# write, cache read. Used for the cost estimate a run reports; check the price
# list before relying on it.
PRICES = {"input": 1.0, "output": 5.0, "cache_write": 1.25, "cache_read": 0.10}
_PLACEHOLDER = re.compile(r"(?<!\{)\{([a-z_]+)\}(?!\})")
_FRONT_MATTER = re.compile(r"\A---\n(.*?\n)?---\n", re.S)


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


def load_prompt(name: str, version: int = 1, directory: Path = PROMPTS) -> Prompt:
    """Read ``{name}.v{version}.md`` from ``fixtures/prompts/``."""
    text = (directory / f"{name}.v{version}.md").read_text(encoding="utf-8")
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


class Usage(BaseModel):
    """Model calls and tokens of a run, and answers served from the cache."""

    calls: int = 0
    cached_answers: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0

    def usd(self) -> float:
        """Estimated cost in USD, from :data:`PRICES`."""
        return (
            self.input_tokens * PRICES["input"]
            + self.output_tokens * PRICES["output"]
            + self.cache_write_tokens * PRICES["cache_write"]
            + self.cache_read_tokens * PRICES["cache_read"]
        ) / 1_000_000

    def report(self) -> dict:
        return {**self.model_dump(), "usd_estimate": round(self.usd(), 4)}


# ``invoke(system, blocks, max_tokens) -> text``; ``blocks`` are Converse
# content blocks, so a caller can put a cache point after a long prefix.
Invoke = Callable[[str, list[dict], int], str]


class Deferred(Exception):
    """A request queued for a batch job, with no answer yet."""


def request_key(model_id: str, system: str, blocks: list[dict], max_tokens: int) -> str:
    """The identity of a request, the same in the queue and in the answers."""
    texts = [block["text"] for block in blocks if "text" in block]
    payload = json.dumps([model_id, system, texts, max_tokens], ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


class BatchQueue:
    """Requests for a Bedrock batch job, and the answers jobs brought back.

    ``directory/pending.jsonl`` holds the queued requests and
    ``directory/answers.jsonl`` the answers fetched by ``scripts/kb_batch.py``.
    A request already answered is served from the answers; any other is queued
    and raises :class:`Deferred`, so a script run in batch mode first collects
    its requests, then, once the jobs are fetched, completes from the answers.
    """

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.answers: dict[str, str] = {}
        answers = directory / "answers.jsonl"
        if answers.exists():
            for line in answers.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    record = json.loads(line)
                    self.answers[record["key"]] = record["text"]
        self.pending: dict[str, dict] = {}
        pending = directory / "pending.jsonl"
        if pending.exists():
            for line in pending.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    record = json.loads(line)
                    if record["key"] not in self.answers:
                        self.pending[record["key"]] = record
        self.deferred = 0

    def ask(
        self, model_id: str, system: str, blocks: list[dict], max_tokens: int
    ) -> str:
        key = request_key(model_id, system, blocks, max_tokens)
        with self._lock:
            if key in self.answers:
                return self.answers[key]
            self.deferred += 1
            self.pending[key] = {
                "key": key,
                "system": system,
                "texts": [block["text"] for block in blocks if "text" in block],
                "max_tokens": max_tokens,
            }
        raise Deferred(key)

    def save(self) -> int:
        """Write the queue; returns how many requests wait for a batch job."""
        with self._lock:
            lines = [json.dumps(r, ensure_ascii=False) for r in self.pending.values()]
            (self.directory / "pending.jsonl").write_text(
                "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8"
            )
            return len(lines)


class Model:
    """A language model behind :data:`Invoke`, with usage accounting.

    ``invoke`` defaults to Bedrock, or to :mod:`development.fake_model` when
    ``model_id`` is ``"fake"``; tests pass their own. With ``batch``, requests
    go to a :class:`BatchQueue` instead: answered ones are returned, others
    raise :class:`Deferred`. Thread safe.
    """

    def __init__(
        self,
        model_id: str = DEFAULT_MODEL,
        region: str = DEFAULT_REGION,
        invoke: Invoke | None = None,
        session: Any = None,
        batch: BatchQueue | None = None,
    ) -> None:
        self.model_id = model_id
        self.usage = Usage()
        self.batch = batch
        self._lock = threading.Lock()
        if batch is not None:
            self._invoke = lambda system, blocks, max_tokens: batch.ask(
                model_id, system, blocks, max_tokens
            )
        elif invoke is None and model_id == "fake":
            from development.fake_model import fake_invoke

            self._invoke = fake_invoke
        else:
            self._invoke = invoke or self._bedrock(model_id, region, session)

    def _bedrock(self, model_id: str, region: str, session: Any) -> Invoke:
        import boto3
        from botocore.config import Config

        session = session or boto3.Session()
        client = session.client(
            "bedrock-runtime",
            region_name=region,
            config=Config(retries={"mode": "adaptive", "max_attempts": 10}),
        )

        def invoke(system: str, blocks: list[dict], max_tokens: int) -> str:
            response = client.converse(
                modelId=model_id,
                system=[{"text": system}],
                messages=[{"role": "user", "content": blocks}],
                inferenceConfig={"maxTokens": max_tokens, "temperature": 0},
            )
            usage = response.get("usage", {})
            with self._lock:
                self.usage.input_tokens += usage.get("inputTokens", 0)
                self.usage.output_tokens += usage.get("outputTokens", 0)
                self.usage.cache_read_tokens += usage.get("cacheReadInputTokens", 0)
                self.usage.cache_write_tokens += usage.get("cacheWriteInputTokens", 0)
            return response["output"]["message"]["content"][0]["text"].strip()

        return invoke

    def __call__(self, system: str, blocks: list[dict], max_tokens: int = 600) -> str:
        with self._lock:
            self.usage.calls += 1
        return self._invoke(system, blocks, max_tokens)

    def text(self, system: str, user: str, max_tokens: int = 600) -> str:
        """Call with a single text block."""
        return self(system, [{"text": user}], max_tokens)


class AnswerCache:
    """Answers stored on disk under the hash of everything that produced them."""

    def __init__(self, directory: Path, usage: Usage | None = None) -> None:
        self.directory = directory
        self.usage = usage
        directory.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def key(*parts: object) -> str:
        return hashlib.sha256("\x1f".join(map(str, parts)).encode()).hexdigest()

    def get(self, key: str) -> Any:
        entry = self.directory / f"{key}.json"
        if not entry.exists():
            return None
        if self.usage is not None:
            self.usage.cached_answers += 1
        return json.loads(entry.read_text(encoding="utf-8"))

    def put(self, key: str, value: Any) -> Any:
        (self.directory / f"{key}.json").write_text(
            json.dumps(value, ensure_ascii=False), encoding="utf-8"
        )
        return value


def parse_json_answer(text: str) -> Any:
    """Parse the JSON object a model answered with, tolerating code fences."""
    cleaned = text.strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end < start:
        raise ValueError(f"no JSON object in the answer: {text[:120]!r}")
    return json.loads(cleaned[start : end + 1])


def pages(folder: Path) -> list[Path]:
    """The Markdown pages of a folder, recursively, in a stable order."""
    return sorted(folder.rglob("*.md"))


def documents(folder: Path) -> list[Path]:
    """The Markdown pages and PDF files of a folder, recursively, in stable order."""
    found = [*folder.rglob("*.md"), *folder.rglob("*.pdf")]
    return sorted(path for path in found if path.is_file())


def is_pdf(path: Path) -> bool:
    """Whether ``path`` is a PDF file, by its extension."""
    return path.suffix.lower() == ".pdf"


def pdf_page_texts(path: Path) -> dict[int, str]:
    """The text of each page of a PDF, ``{page_number: text}``, 1-based.

    It goes through :class:`~duckdb_vectors.chunkers.pdf.PdfChunker`, so the
    scripts read a page as the indexer does: the embedded text layer, or a local
    OCR for a scanned page. The PDF is never modified.
    """
    chunker = PdfChunker()
    try:
        return chunker.page_texts(path)
    finally:
        chunker.end_indexing()


def file_crc(path: Path) -> str:
    """The CRC32 of the bytes of a file, as 8 hex digits.

    It fits a PDF, which has no front matter to leave out: a re-saved PDF with
    the same text is a different file.
    """
    return f"{zlib.crc32(path.read_bytes()):08x}"


def document_crc(path: Path) -> str:
    """The ``crc`` of a document: the file bytes for a PDF, the body of a page."""
    if is_pdf(path):
        return file_crc(path)
    return page_crc(path.read_text(encoding="utf-8"))


def split_front_matter(text: str) -> tuple[str, str]:
    """Return ``(front_matter_text, body)``; the front matter is empty if none."""
    match = _FRONT_MATTER.match(text)
    if not match:
        return "", text
    return match.group(1) or "", text[match.end() :]


def read_front_matter(text: str) -> dict:
    """The parsed front matter of a page, or an empty mapping."""
    front, _ = split_front_matter(text)
    try:
        parsed = yaml.safe_load(front) if front else {}
    except yaml.YAMLError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def set_front_matter_key(text: str, key: str, value: Any) -> str:
    """Return the page with the top-level front matter ``key`` set to ``value``.

    Only that key's block is rewritten, at the end of the front matter; every
    other line is kept as written. ``None`` removes the key. A page without
    front matter gains one.
    """
    front, body = split_front_matter(text)
    kept: list[str] = []
    skipping = False
    for line in front.splitlines():
        if line.startswith(f"{key}:"):
            skipping = True
            continue
        if skipping and (line.startswith((" ", "\t", "-")) or not line.strip()):
            continue
        skipping = False
        kept.append(line)
    if value is not None:
        dumped = yaml.safe_dump(
            {key: value}, sort_keys=False, allow_unicode=True, width=88
        )
        kept.extend(dumped.rstrip("\n").splitlines())
    if not kept:
        return body
    return "---\n" + "\n".join(kept) + "\n---\n" + body


def page_crc(text: str) -> str:
    """The CRC32 of a page body, as 8 hex digits.

    The front matter is left out, so writing tags or the CRC never changes it.
    Line endings are normalized and trailing whitespace is stripped, so that
    formatting noise does not count as an edit.
    """
    _, body = split_front_matter(text)
    lines = body.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    normalized = "\n".join(line.rstrip() for line in lines).rstrip("\n")
    return f"{zlib.crc32(normalized.encode('utf-8')):08x}"


def is_current(text: str, complete: bool, stored: Any = None) -> bool:
    """Whether the stored ``crc`` matches the body and the page is ``complete``.

    ``complete`` says the page already holds what the caller would write, so a
    match alone never hides work that another command has not done yet. The
    ``crc`` is the front matter's unless ``stored`` gives the one read from the
    sidematter.
    """
    if stored is None:
        stored = read_front_matter(text).get(CRC_KEY)
    return complete and isinstance(stored, str) and stored == page_crc(text)


TARGETS = ("sidematter", "frontmatter")


def target_for(path: Path, target: str) -> str:
    """The file the scripts write to for ``path``: a PDF has no front matter."""
    return "sidematter" if is_pdf(path) else target


def pdf_is_current(path: Path, complete: bool, stored: Any = None) -> bool:
    """Whether the stored ``crc`` matches the PDF bytes and it is ``complete``."""
    return complete and isinstance(stored, str) and stored == file_crc(path)


def read_target(path: Path, target: str) -> dict:
    """The metadata mapping of a page in the file the scripts write to."""
    if target == "sidematter":
        return read_sidematter(path)
    return read_front_matter(path.read_text(encoding="utf-8"))


def write_sidematter(path: Path, values: dict[str, Any]) -> bool:
    """Set top-level keys in the sidematter file of ``path``; ``None`` removes one.

    Other keys are kept. The file is created when needed and deleted when it
    ends up empty. Returns whether the file changed.
    """
    side = sidematter_path(path)
    current = read_sidematter(path)
    updated = dict(current)
    for key, value in values.items():
        if value is None:
            updated.pop(key, None)
        else:
            updated[key] = value
    if updated == current:
        return False
    if updated:
        dumped = yaml.safe_dump(updated, sort_keys=False, allow_unicode=True, width=88)
        side.write_text(dumped, encoding="utf-8")
    else:
        side.unlink(missing_ok=True)
    return True


def set_crc(text: str) -> str:
    """Return the page with its top-level ``crc`` set to the CRC of its body."""
    return set_front_matter_key(text, CRC_KEY, page_crc(text))


class _SheetDumper(yaml.SafeDumper):
    """Long text as ``|`` blocks, empty fields as blanks to fill in."""


def _represent_text(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    if "\n" in value or len(value) > 80:
        value = "\n".join(line.rstrip() for line in value.strip().splitlines())
        return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", value)


def _represent_blank(dumper: yaml.SafeDumper, _: None) -> yaml.ScalarNode:
    return dumper.represent_scalar("tag:yaml.org,2002:null", "")


_SheetDumper.add_representer(str, _represent_text)
_SheetDumper.add_representer(type(None), _represent_blank)


def write_sheet(
    path: Path,
    records: list[dict],
    header: str = "",
    hints: dict[str, str] | None = None,
) -> None:
    """Write a sheet for a person to fill in, as YAML.

    Fields to fill are ``None`` and come out blank; ``hints`` maps a field to
    the comment written after it wherever it is blank. ``header`` becomes a
    comment block at the top of the file.
    """
    text = yaml.dump(
        records,
        Dumper=_SheetDumper,
        sort_keys=False,
        allow_unicode=True,
        width=88,
    )
    for field, hint in (hints or {}).items():
        pattern = rf"^(\s*(?:- )?{re.escape(field)}:)$"
        text = re.sub(pattern, rf"\1  # {hint}", text, flags=re.MULTILINE)
    comment = "".join(f"# {line}".rstrip() + "\n" for line in header.splitlines())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(comment + ("\n" if comment else "") + text, encoding="utf-8")


def read_sheet(path: Path) -> list[dict]:
    """The records of a sheet written by :func:`write_sheet`."""
    return yaml.safe_load(path.read_text(encoding="utf-8")) or []


def chunk_folder(folder: Path) -> list[Chunk]:
    """The folder's chunks, exactly as ``duckdb-vectors index`` cuts them."""
    return list(resolve_chunker("composite").chunk_folder(folder, recursive=True))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False), encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def build_index(
    chunks: list[Chunk],
    db_path: Path,
    backend: str,
    tag_fields: list[str] | None = None,
    tag_bm25: bool = False,
    embedder: Any = None,
    embed_tags: bool = True,
) -> Any:
    """Index ``chunks`` into a fresh store at ``db_path`` and reopen it.

    The same write path as ``duckdb-vectors index``: tagged text is embedded and
    fingerprinted, and the keyword index holds tags when ``tag_bm25`` is set.
    ``embed_tags=False`` embeds the raw chunk text even with ``tag_fields``, to
    put tags in the keyword index only. ``embedder`` lets several indexes share
    one loaded (or caching) model.
    """
    import datetime

    from duckdb_vectors.config import Settings
    from duckdb_vectors.etag import compute_etag
    from duckdb_vectors.store import VectorStore

    settings = Settings(
        db_path=str(db_path),
        backend=backend,
        tag_fields=tag_fields or [],
        tag_bm25=tag_bm25,
    )
    store = VectorStore(settings=settings, embedder=embedder)
    texts = store.embedded_texts(chunks) if embed_tags else [c.text for c in chunks]
    vectors = store.embedder.embed(texts)
    rows = [
        (
            chunk,
            compute_etag(text, store.embedder.model_identifier, store.dimensions),
            v,
        )
        for chunk, text, v in zip(chunks, texts, vectors, strict=True)
    ]
    store._write_rows(rows, datetime.datetime.now(datetime.UTC))
    store.close()
    return VectorStore(settings=settings, embedder=store.embedder)


class CachedEmbedder:
    """Embeds each distinct text once and shares the vectors between indexes."""

    def __init__(self, embedder: Any) -> None:
        self._embedder = embedder
        self._cache: dict[str, list[float]] = {}

    @property
    def model_identifier(self) -> str:
        return self._embedder.model_identifier

    @property
    def dimensions(self) -> int:
        return self._embedder.dimensions

    def embed(self, texts: list[str]) -> list[list[float]]:
        missing = list(dict.fromkeys(t for t in texts if t not in self._cache))
        if missing:
            for text, vector in zip(
                missing, self._embedder.embed(missing), strict=True
            ):
                self._cache[text] = vector
        return [self._cache[text] for text in texts]
