"""Build the conformance set of the read-only TypeScript SDK (#175).

The contract between the Python package and another reader is the DuckDB file.
This script indexes fixtures of this repository, asks their questions with the
Python package, and writes what it answers. The other implementation opens the
same files and must answer the same.

Each corpus gets a folder with ``kb.duckdb`` and ``expected.json``: the tokens
and the vector of each question, both rankings, the fused results, the attributes
that a filter accepts, and documents as they are read from the stored chunks. The
filters are those of the MCP tools, with the built-in fields. The folder
``refused`` holds files that a reader must not search, one that it must accept,
and filters that it must not accept. The corpus ``long`` is made here: one
document longer than a reading returns by default. So are ``twins``, two documents
with one name, ``codes``, texts that differ by a code with digits, and ``memory``,
notes of agents beside a document (#176).

The folder ``writes`` is for a reader that also writes notes (#203): a knowledge base
to start from, calls of the MCP tools with what Python answers, and the files and the
rows that these calls leave.

Run from the repository root:

    $ python -m scripts.make_conformance_set
    $ python -m scripts.make_conformance_set --embeddings hashing

The default model is downloaded on first use. The output goes to
``tmp/conformance``, which git ignores.
"""

from __future__ import annotations

import argparse
import datetime
import json
import shutil
from pathlib import Path
from typing import Any

import duckdb
import yaml
from pydantic import BaseModel

from development.memory_testing import (
    CREATED,
    call_tool,
    forget_settings,
    memory_base,
    new_note,
    serve_memory,
    stored,
    write_note,
)
from development.paths import FIXTURES, REPO_ROOT
from duckdb_vectors import VectorStore, catalog, index_folder, schema
from duckdb_vectors.config import DEFAULT_GET_MAX_BYTES
from duckdb_vectors.edits import LabelError, set_block
from duckdb_vectors.embedders.base import embed_queries
from duckdb_vectors.filters import FIELDS, FilterError, compile_filters
from duckdb_vectors.manifest import load_manifest
from duckdb_vectors.memory import names_status
from duckdb_vectors.models import json_native
from duckdb_vectors.notes import NoteLinks

DEFAULT_OUTPUT = REPO_ROOT / "tmp" / "conformance"
TOP_K = 10
LONG = "long"
LONG_PAGES = "long-pages"
TWINS = "twins"
TWINS_PAGES = "twins-pages"
CODES = "codes"
WRITES = "writes"
CODES_PAGES = "codes-pages"
MEMORY = "memory"
MEMORY_PAGES = "memory-pages"

# Questions that stress the tokenizers more than the meaning.
EDGE_QUERIES = (
    "BACKUPS",
    "l'été à Zürich, 20 % off!",
    "backups 🦆 emoji",
    "🦆",
    " ",
    "  two   spaces\tand a tab\nand a line  ",
    "it's a \"quoted\" -- 'phrase'; DROP TABLE chunks",
    "zzzxqv",
    "?!",
    "retention " * 200,
    # Over the 512 tokens that the default model reads, unknown ones included.
    "🦆 zzzxqv " * 100 + "backups " * 600,
)

# Codes and numbers, which the keyword search finds and the vectors miss.
CODE_QUERIES = (
    "E404",
    "e500",
    "404",
    "E999",
    "ISO-9001",
    "9001",
    "v2.0.0",
    "l'été 2026",
)

# The first two are answered by an attribute of a note only.
MEMORY_QUERIES = ("zorglub", "invoice-team", "how long does a refund take?")

MEMORY_FILTERS: tuple[dict[str, Any], ...] = (
    {"memory.kind": "semantic"},
    {"memory.status": "active"},
    {"memory.status": "superseded"},
    {"memory.tags": {"in": ["invoice-team", "travel"]}},
    {"memory.created": {"gte": "2026-12-27"}},
    {"memory.links.supersedes": "20261226-refund-delay"},
    {"memory.id": {"exists": False}},
    {"memory.status": "active", "locator": {"prefix": "file://memory/"}},
)

TYPED_FILTERS: tuple[dict[str, Any], ...] = (
    {"audience": "staff"},
    {"audience": {"ne": "staff"}},
    {"audience": {"eq": "STAFF", "caseInsensitive": True}},
    {"topics": {"in": ["sql", "reliability"]}},
    {"topics": {"nin": ["sql"]}},
    {"topics": {"all": ["sql", "duckdb"]}},
    {"priority": {"gte": 2}},
    {"priority": {"gt": 0, "lt": 3}},
    {"priority": {"in": [1, "3"]}},
    {"reviewed": {"eq": True}},
    {"reviewed": {"exists": False}},
    {"date": {"gte": "2026-01-01"}},
    {"kind": {"prefix": "run"}},
    {"kind": {"contains": "uid"}},
    {"priority": {"type": "number"}},
    {"audience": "staff", "priority": {"lte": 3}},
    {"title": {"contains": "guide", "caseInsensitive": True}},
    {"title": {"prefix": "Detect"}},
    {"$.title": {"contains": "guide", "caseInsensitive": True}},
    {"$.title": {"exists": False}},
    {"position": {"gte": 1}},
    {"locator": {"in": ["notes.md", "file://incidents.md"]}},
    {"locator": {"prefix": "file://public"}},
    {"indexed_at": {"gte": "2020-01-01T00:00:00+02:00"}},
    {"indexed_at": {"lt": "2020-01-01"}},
    {"indexed_at": {"gte": "20200101T000000.123456Z"}},
    # Values that a parameter without a type would round, or read as text.
    {"position": {"gt": 0.5}},
    {"priority": {"lt": 2.5}},
    {"priority": {"in": [1, 2.0, "staff", True]}},
    {"priority": {"nin": [1, "staff"]}},
    {"priority": "2"},
    {"audience": "it's"},
    # The full path of a list, with its mark and without.
    {"$.topics[*]": "sql"},
    {"$.topics": "sql"},
    {"locator": {"ne": "notes.md"}},
    {"title": {"nin": ["Notes"], "caseInsensitive": True}},
    # Exact matches on the text of the chunks (#191).
    {"text": {"contains": "the"}},
    {"text": {"contains": "THE", "caseInsensitive": True}},
    {"text": {"contains": "no such text"}},
    {"text": {"matches": r"\b(install|page)\w*"}},
    {"text": {"matches": r"^[A-Z]\W?", "caseInsensitive": True}},
    {"text": {"matches": "(?m)^[a-z]", "contains": "a"}, "position": {"gte": 0}},
    {"locator": {"matches": r"(notes|incidents)\.md$"}},
    {"topics": {"matches": "^(sql|duck)"}},
    {"kind": {"matches": "^RUN", "caseInsensitive": True}},
)

SKOS_FILTERS: tuple[dict[str, Any], ...] = (
    {"skos.subject": {"under": "kb:database"}},
    {"skos.subject": {"under": "kb:duckdb"}},
    {"skos.subject": {"eq": "kb:postgresql"}},
    {"$.skos.subject[*]": {"under": "kb:database"}, "position": {"gte": 0}},
)

REFUSED_FILTERS: tuple[dict[str, Any], ...] = (
    {},
    {"audience": {"like": "x"}},
    {"audience": {}},
    {"audience": {"in": []}},
    {"audience": {"in": "staff"}},
    {"audience": {"exists": "yes"}},
    {"a'; DROP TABLE chunks": "x"},
    {"audience": {"eq": None}},
    {"missing": {"eq": "x"}},
    {"audiance": "staff"},
    {"title": {"gt": "a"}},
    {"title": {"exists": True}},
    {"position": {"prefix": "1"}},
    {"indexed_at": {"gte": "soon"}},
    {"skos.subject": {"under": "kb:database"}},
    {"audience": {"under": "kb:database"}},
    {"audience": {"caseInsensitive": True}},
    {"audience": {"type": 3}},
    {"audience": ["staff"]},
    {"audience": {"in": [["staff"]]}},
    {"position": {"eq": True}},
    {"position": {"eq": "1"}},
    {"locator": {"in": [1]}},
    {"indexed_at": {"gte": 5}},
    {"indexed_at": {"gte": "2026-02-30"}},
    {"cluster_group": "draft/1"},
    {"text": {"matches": "a(?=b)"}},
    {"text": {"matches": r"(a)\1"}},
    {"kind": {"matches": "(a"}},
    {"text": {"matches": ""}},
    {"text": {"matches": 3}},
    {"text": {"contains": 3}},
    {"position": {"matches": "1"}},
)
# Expressions that DuckDB refuses. Both packages say the same about each one (#191).
REFUSED_EXPRESSIONS = (
    "a(?=b)",
    "a(?!b)",
    "(?<=a)b",
    "(?>a)",
    "(?x)a",
    r"(a)\1",
    r"\Z",
    "a++",
    "a{1001}",
    "*a",
    "(a",
    "a)",
    "[a",
    "[z-a]",
    "a\\",
    "",
)
# The refused filters are about the attributes of this corpus.
FILTERED = "typed-metadata"

_FIELD_TYPES = {"text": "string", "number": "number", "time": "time"}


class Corpus(BaseModel):
    """A folder of pages, with the questions and the filters to try on it."""

    name: str
    pages: Path
    questions: Path | None = None
    queries: tuple[str, ...] = ()
    filters: tuple[dict[str, Any], ...] = ()
    manifest: Path | None = None

    def asked(self) -> list[str]:
        """The questions of the file, if any, then the fixed queries."""
        found: list[str] = []
        if self.questions is not None:
            for document in yaml.safe_load_all(self.questions.read_text("utf-8")):
                entries = document if isinstance(document, list) else [document]
                found += [entry["question"] for entry in entries if entry]
        return found + list(self.queries)


CORPORA = (
    Corpus(
        name="tagged",
        pages=FIXTURES / "tagged",
        questions=FIXTURES / "tagged" / ".questions-and-answers.yaml",
        queries=EDGE_QUERIES,
    ),
    Corpus(
        name="typed-metadata",
        pages=FIXTURES / "typed-metadata" / "pages",
        queries=("install the package", "who to page for an incident"),
        filters=TYPED_FILTERS,
    ),
    Corpus(
        name="skos",
        pages=FIXTURES / "skos",
        queries=("which file format for exports", "Postgres"),
        filters=SKOS_FILTERS,
        manifest=FIXTURES / "skos" / ".duckdb-vectors.yaml",
    ),
    Corpus(
        name="multilingual",
        pages=FIXTURES / "multilingual" / "pages",
        questions=FIXTURES / "multilingual" / "questions.yaml",
    ),
)


def write_long_pages(folder: Path) -> Path:
    """One document over the default limit of a reading, with accents in it."""
    folder.mkdir(parents=True)
    lines = ["# Journal de l'été"]
    size = 0
    while size <= DEFAULT_GET_MAX_BYTES * 5 // 4:
        day = len(lines) // 4 + 1
        entry = f"Relevé n° {day} : température mesurée à l'aube, {day % 40} °C."
        lines += ["", f"## Journée {day}", "", " ".join([entry] * 4)]
        size = len("\n".join(lines).encode())
    (folder / "journal.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return folder


def write_twin_pages(folder: Path) -> Path:
    """Two documents with one name, whose slugs need the hash of their locator."""
    folder.mkdir(parents=True)
    pages = {
        "notes.md": "# Backups\n\nBackups run at night.\n",
        "notes.html": "<html><body><h1>Repairs</h1><p>A week.</p></body></html>\n",
    }
    for name, text in pages.items():
        (folder / name).write_text(text, encoding="utf-8")
    return folder


def write_code_pages(folder: Path) -> Path:
    """Short texts that only a code or a number tells apart."""
    folder.mkdir(parents=True)
    pages = {
        "gateway.md": "# Gateway\n\nThe code E404 of the gateway.\n",
        "server.md": "# Server\n\nThe code E500 of the gateway.\n",
        "page.md": "# Page\n\nThe error 404 of the site.\n",
        "quality.md": "# Quality\n\nThe norm ISO-9001 of the site.\n",
        "safety.md": "# Safety\n\nThe norm ISO-45001 of the site.\n",
        "releases.md": "# Releases\n\nVersion v2.0.0, then v3.1.0, in l'été 2026.\n",
    }
    for name, text in pages.items():
        (folder / name).write_text(text, encoding="utf-8")
    return folder


def write_memory_pages(folder: Path) -> Path:
    """A document, and three notes of which one replaces another."""
    manifest = memory_base(folder)
    memory = Path(manifest.pages) / "memory" / "2026"
    old = stored(
        new_note(keywords=["zorglub", "delay", "consumer"]),
        id="20261226-refund-delay",
        created=CREATED - datetime.timedelta(days=1),
        status="superseded",
        revision=2,
    )
    new = stored(
        new_note(
            text="Refunds take 14 days.\n\n## Since\n\nSince the policy of January.",
            tags=["invoice-team"],
            links=NoteLinks(supersedes=[old.id]),
        )
    )
    event = stored(
        new_note(
            text="L'équipe a visité Zürich en été.",
            title="Visite à Zürich",
            kind="episodic",
            keywords=["Zürich", "équipe", "été"],
            tags=["travel"],
            context="A trip of the team.",
            observed="2026-07-14",
        ),
        id="20261227-visite-a-zurich",
    )
    for note in (old, new, event):
        write_note(memory, note)
    return folder


def _tokens(store: VectorStore, text: str) -> list[int] | None:
    """The token ids of the model, or ``None`` for an embedder without them."""
    tokenizer = getattr(store.embedder, "_tokenizer", None)
    return list(tokenizer().encode(text).ids) if tokenizer else None


def _case(
    store: VectorStore,
    query: str,
    filter: dict[str, Any] | None,
    concepts: dict[str, str] | None,
) -> dict[str, Any]:
    """One question, with every intermediate result a reader can compare."""
    embedding = embed_queries(store.embedder, [query])[0]
    depth = TOP_K * 4
    # As the MCP tool: a replaced note comes back when the filter asks for it.
    current = not names_status(filter)
    hidden = store._replaced_notes() if current else ""
    hits = store.query(
        query,
        top_k=TOP_K,
        filter=filter,
        fields=True,
        concepts=concepts,
        current_notes=current,
    )
    return {
        "query": query,
        "filter": filter,
        "tokens": _tokens(store, query),
        "embedding": embedding,
        "vector_ranking": store._vector_ranking(
            embedding, depth, filter, None, True, concepts, None, hidden
        ),
        "text_ranking": store._text_ranking(
            query, depth, filter, None, True, concepts, None, hidden
        ),
        "results": [
            {
                "chunk_id": hit.chunk.chunk_id,
                "fragment": hit.fragment,
                "score": hit.score,
                "vector_rank": hit.vector_rank,
                "text_rank": hit.text_rank,
            }
            for hit in hits
        ],
    }


def _attributes(con: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    """What a filter accepts: the built-in fields, then the attributes by name.

    The groups of a draft are not in the SDK, so ``cluster_group`` is left out.
    """
    listed = [
        {"name": name, "types": [_FIELD_TYPES[kind]], "list": False}
        for name, (_, kind) in FIELDS.items()
        if kind in _FIELD_TYPES
    ]
    rows = con.execute(
        "SELECT substr(regexp_replace(path, '\\[\\*\\]$', ''), 3) AS name, "
        "list_sort(list(DISTINCT type)), bool_or(ends_with(path, '[*]')) "
        "FROM chunk_attributes GROUP BY name ORDER BY name"
    ).fetchall()
    # A built-in field owns the bare name.
    return listed + [
        {"name": f"$.{name}" if name in FIELDS else name, "types": types, "list": many}
        for name, types, many in rows
    ]


def _reads(store: VectorStore) -> list[dict[str, Any]]:
    """Each document by its locator, its slug, a fragment and a chunk id."""
    reads = []
    for locator, slug in sorted(store.locator_slugs().items()):
        last = store.chunks_of_locator(locator)[-1]
        count = len(store.chunks_of_locator(locator))
        for reference, options in (
            (locator, {}),
            (slug, {"max_lines": 1}),
            (f"{slug}#{count}", {}),
            (last.chunk_id, {"line_numbers": False}),
            (slug, {"from_line": 2, "max_bytes": 40}),
        ):
            document = store.get_document(reference, **options)
            reads.append(
                {
                    "reference": reference,
                    "options": options,
                    "document": document.model_dump(),
                }
            )
    return reads


def build_corpus(corpus: Corpus, out: Path, embeddings: str) -> Path:
    """Index one corpus into ``out``, and write what Python answers on it."""
    folder = out / corpus.name
    folder.mkdir(parents=True)
    database = folder / "kb.duckdb"
    with VectorStore(
        db_path=str(database), embeddings=embeddings, manifest=corpus.manifest
    ) as store:
        index_folder(store, corpus.pages)
    with VectorStore(
        db_path=str(database), embeddings=embeddings, manifest=corpus.manifest
    ) as store:
        concepts = catalog.concept_iris(store._con)
        queries = corpus.asked()
        cases = [_case(store, query, None, concepts) for query in queries]
        cases += [
            _case(store, query, filter, concepts)
            for filter in corpus.filters
            for query in queries
        ]
    # A store without the manifest does not know the pages: it reads documents
    # from the chunks, as a reader that has only the file.
    with VectorStore(db_path=str(database), embeddings=embeddings) as store:
        expected = {
            "corpus": corpus.name,
            "model": store.embedder.model_identifier,
            "dimensions": store.dimensions,
            "top_k": TOP_K,
            "concepts": concepts,
            "documents": store.locator_slugs(),
            "attributes": _attributes(store._con),
            "cases": cases,
            "reads": _reads(store),
        }
    _write(folder / "expected.json", expected)
    return database


def build_refused(database: Path, filtered: Path, out: Path) -> None:
    """Copies of ``database`` that a reader must refuse, and filters too.

    One copy has no error: a reader must accept it.
    """
    folder = out / "refused"
    folder.mkdir(parents=True)
    breaks = {
        "other-model": (
            "model",
            "UPDATE index_state SET value = json_object('model', 'other:model', "
            "'dimensions', json_extract(value, '$.dimensions')) "
            "WHERE key = 'embedding_model'",
        ),
        "other-dimensions": (
            "dimensions",
            "DROP INDEX idx_chunks_chunk_id; DROP INDEX idx_chunks_etag; "
            "ALTER TABLE chunks ALTER embedding SET DATA TYPE FLOAT[2] "
            "USING [1, 0]::FLOAT[2]",
        ),
        "old-schema": ("schema", "DROP TABLE chunk_attributes"),
        "newer-schema": (
            "newer",
            f"UPDATE index_state SET value = '{schema.SCHEMA_VERSION + 1}' "
            f"WHERE key = '{schema.SCHEMA_KEY}'",
        ),
        "unreadable-schema": (
            "newer",
            f"UPDATE index_state SET value = 'next' WHERE key = '{schema.SCHEMA_KEY}'",
        ),
        "stale-keywords": (
            "keyword-index",
            "UPDATE index_state SET value = 'stale' WHERE key = 'keyword_index'",
        ),
        "no-keywords": ("keyword-index", "DROP SCHEMA fts_main_chunks CASCADE"),
        "no-chunks": ("empty", "DELETE FROM chunks"),
        # Built before the version was recorded, with the tables of today.
        "no-version": (
            None,
            f"DELETE FROM index_state WHERE key = '{schema.SCHEMA_KEY}'",
        ),
    }
    files = []
    for name, (error, sql) in breaks.items():
        path = folder / f"{name}.duckdb"
        shutil.copyfile(database, path)
        with duckdb.connect(str(path)) as con:
            con.execute(sql)
        files.append({"file": path.name, "error": error})
    with duckdb.connect(str(folder / "no-index.duckdb")) as con:
        con.execute("CREATE TABLE other (a INTEGER)")
    files.append({"file": "no-index.duckdb", "error": "empty"})
    with duckdb.connect(str(filtered), read_only=True) as con:
        known = [
            path
            for (path,) in con.execute("SELECT path FROM chunk_attributes").fetchall()
        ]
    for filter in REFUSED_FILTERS:
        try:
            compile_filters(filter, known, fields=True)
        except FilterError:
            continue
        raise AssertionError(f"Python accepts the filter {filter!r}")
    expressions = []
    for expression in REFUSED_EXPRESSIONS:
        try:
            compile_filters({"text": {"matches": expression}}, known, fields=True)
        except FilterError as error:
            expressions.append({"expression": expression, "message": str(error)})
            continue
        raise AssertionError(f"Python accepts the expression {expression!r}")
    _write(
        folder / "expected.json",
        {
            "files": files,
            "filters_on": FILTERED,
            "filters": list(REFUSED_FILTERS),
            "expressions": expressions,
        },
    )


# What a person can write, and YAML 1.1 reads in its own way.
_BY_HAND = """\
---
title: Codes de l'équipe  # by hand
memory:
  id: team-codes
  kind: procedural
  created: 2026-11-03
  # An offset, and no seconds.
  observed: 2026-11-02T09:30:00+02:00
count: 017
big: 1_000
ratio: 1.0
---

The codes of the team are in the safe.
"""
_BY_HAND_ATTRIBUTES = """\
# Kept by Ana.
owner: "Ana"
approved: yes
opens: 12:30
memory:
  keywords: [safe, code, team]
  tags: [security]
  context: 'Where the codes are.'
  status: active
  review: on
  weight: 1e3
  due: 2027-02-01
after: ~  # the end
"""
_ANCHORED = """\
memory: &shared
  keywords: [anchor, chain, port]
  tags: [boats]
  context: An anchor in YAML.
  status: active
copy: *shared
"""
_QUESTION = {
    "title": "Refund delay",
    "text": "Refunds take 30 days for consumers.",
    "kind": "semantic",
    "keywords": ["refund", "delay", "consumer"],
    "tags": ["billing"],
    "context": "Delay of refunds, from the policy of 2026.",
}


def write_writable_base(folder: Path) -> None:
    """Documents, and notes that a person wrote in several ways."""
    extra = "bm25: true\nprefix:\n  fields: ['title: $.title']\n"
    manifest = memory_base(folder, extra=extra)
    memory = Path(manifest.pages) / "memory"
    memory.mkdir()

    def write(name: str, text: str, attributes: str | None = None) -> None:
        (memory / f"{name}.md").write_bytes(text.encode())
        if attributes is not None:
            side = memory / f"{name}.md.sidematter.yaml"
            side.write_bytes(attributes.encode())

    write("codes", _BY_HAND, _BY_HAND_ATTRIBUTES)
    short = "---\nmemory:\n  id: {}\n  kind: semantic\n  created: 2026-10-01\n{}---\n\n"
    write("anchored", short.format("anchored", "") + "Boats wait.", _ANCHORED)
    fixed = "  status: active\n"
    write("fixed", short.format("fixed", fixed) + "A status in the note.\n")
    write("twin-1", short.format("twin", fixed) + "One.\n")
    write("twin-2", short.format("twin", fixed) + "Two.\n")
    write("not-a-note", "# No attribute\n")


def _writes() -> list[tuple[str, dict[str, Any]]]:
    """The calls, in their order. ``{n}`` is the id of the n-th note written."""

    def note(**changes: Any) -> dict[str, Any]:
        return {**_QUESTION, **changes}

    def one(**changes: Any) -> tuple[str, dict[str, Any]]:
        return "remember", {"notes": [note(**changes)]}

    long = " ".join(["word"] * 301)
    return [
        ("recall", {}),
        ("remember", {"notes": [note()], "dry_run": True}),
        one(origin=["file://policy.md", "file://policy.md#delay", "session 12"]),
        one(),
        one(text="  Refunds take 30 days for consumers.\r\n", title="Same text"),
        (
            "remember",
            {
                "notes": [
                    note(
                        title="Refund delay",
                        text="Refunds take 14 days for consumers.\n\n- since January\n",
                        tags=["Billings", "refund policy"],
                        links={"supersedes": ["{0}"], "related": ["team-codes"]},
                        observed="2026-12-26",
                    ),
                    note(
                        title="Équipe: l'été à Zürich #1 🎉",
                        text="L'équipe a visité Zürich.\n\n```yaml\na: 'b'\n```",
                        kind="episodic",
                        keywords=["Zürich", "zürich", "équipe", "yes", "2026", "a: b"],
                        tags=["Travel", "c++"],
                        context="A 'trip' of the \"team\": 100% fun — 旅行.",
                        observed="2026-07-14T10:00:00+02:00",
                        origin=["https://example.com/a?b=c#d"],
                    ),
                ]
            },
        ),
        # Another note replaces one that a person wrote: the rest of its file stays.
        one(
            title="Codes",
            text="The codes of the team are in the vault.",
            keywords=["vault", "code", "team"],
            tags=["security"],
            context="Where the codes are.",
            links={"supersedes": ["team-codes"]},
        ),
        # Tags that are nearly those of other notes, and one that is not.
        (
            "remember",
            {
                "notes": [
                    note(
                        text="Tags with another spelling.",
                        tags=["billing", "refundpolicy", "travels", "securty", "new"],
                    ),
                    note(text="A tag that exists.", tags=["security"]),
                ],
                "dry_run": True,
            },
        ),
        # Refused, with nothing written.
        one(title="", keywords=["one"], tags=[], context="a\nb"),
        one(text=long),
        one(text="Bad date.", observed="yesterday"),
        one(text="No zone.", observed="2026-12-27T10:00:00"),
        one(text="Lost.", links={"related": ["no-such-note"]}),
        one(text="Two notes.", links={"related": ["twin"]}),
        one(text="In the note.", links={"supersedes": ["fixed"]}),
        one(text="Anchored.", links={"supersedes": ["anchored"]}),
        ("remember", {"notes": []}),
        # What an agent then finds.
        ("recall", {}),
        ("recall", {"query": "refund delay", "top_k": 1}),
        (
            "recall",
            {"query": "where are the codes", "filters": {"memory.tags": "security"}},
        ),
        ("recall", {"filters": {"memory.status": "superseded"}}),
        ("recall", {"filters": {"memory.kind": "procedural"}}),
        ("recall", {"ids": ["{0}", "{1}", "team-codes", "lost", "{0}"]}),
        ("recall", {"ids": ["{0}"], "query": "x"}),
        ("recall", {"filters": {"nothing": "x"}}),
        (
            "search",
            {"query": "refunds", "attributes": ["memory.tags", "document.path"]},
        ),
        (
            "search",
            {"query": "refunds", "filters": {"memory.status": {"exists": True}}},
        ),
        ("search", {"query": "codes of the team", "top_k": 2, "format": "context"}),
        ("list_chunks", {}),
        ("list_chunks", {"limit": 2, "attributes": ["memory.kind", "count", "ratio"]}),
        (
            "list_chunks",
            {
                "filters": {"text": {"contains": "THE", "caseInsensitive": True}},
                "excerpts": True,
            },
        ),
        ("list_chunks", {"attributes": ["text"]}),
        ("read_document", {"reference": "file://memory/codes.md"}),
        (
            "read_document",
            {"reference": "backup", "line_numbers": False, "max_lines": 1},
        ),
        ("read_document", {"reference": "policy#9"}),
        ("describe_database", {}),
    ]


# Texts that YAML 1.1, which Python reads, and YAML 1.2 read differently, and others
# where a small reader is often wrong.
_YAML = (
    "a: yes\nb: No\nc: on\nd: OFF\ne: y\nf: true\ng: TRUE\nh: tRue\n",
    "a: 017\nb: 0o17\nc: 0x1F\nd: 0b101\ne: 1_000\nf: +7\ng: 08\nh: 190:20:30\n",
    "a: 1.0\nb: 1e3\nc: 1.0e+3\nd: .5\ne: 12:30.5\nf: .inf\ng: 1.\nh: 685.230_15e+03\n",
    "a: 2026-12-27\nb: 2026-12-27 10:00:00\nc: 2026-12-27T10:00:00.5+02:00\n",
    "a: '2026-12-27'\nb: 2026-1-2\nc: 2026-01-02t03:04:05Z\nd: 26-01-02\n",
    "a: ~\nb:\nc: null\nd: Null\ne: 'null'\nf: !!str 12\ng: !!int '12'\n",
    "a: &x [1, 2]\nb: *x\nc: {d: e, f: [g]}\n",
    "base: &b {a: 1, c: 2}\nd:\n  <<: *b\n  c: 3\n",
    "a: |\n  one\n  two\nb: >-\n  three\n  four\n\n  five\nc: |+\n  six\n\n",
    "a: 'it''s'\nb: \"tab\\t\\u00e9\\x41\"\nc: plain # comment\nd: a#b\n",
    "2: a\ntrue: b\n2026-12-27: c\n1.5: d\n",
    "a: =\n",
    "é: 旅行\n'🎉': 🎉\n",
)
_BLOCKS = (
    "",
    "# Only a comment\n",
    "owner: Ana\n",
    "owner: Ana",
    "memory: {status: active}\nowner: Ana\n",
    "a: 1\n\nmemory:\n  status: active\n\n# About b\nb: 2\n",
    "a: 1\r\nmemory:\r\n  status: active\r\nb: 2\r\n",
    "---\nmemory:\n  status: active\n",
    "memory:\n  status: active\n...\n",
    "'memory': old\nb: yes\n",
    "{memory: {a: 1}, b: 2}\n",
    "memory: &m {a: 1}\nb: *m\n",
    "- a\n- b\n",
    "a: [1\n",
)


def _yaml_cases() -> dict[str, Any]:
    """What Python reads in texts of YAML, writes, and changes in a file."""
    value = {"status": "superseded", "tags": ["a", "yes", "1.0"], "context": "x: y"}
    blocks = []
    for text in _BLOCKS:
        try:
            blocks.append({"before": text, "after": set_block(text, "memory", value)})
        except LabelError:
            blocks.append({"before": text, "after": None})
    read = []
    for text in _YAML:
        try:
            held = yaml.safe_load(text)
        except yaml.YAMLError:
            read.append({"yaml": text, "json": None})
            continue
        dumped = yaml.safe_dump(held, sort_keys=False, allow_unicode=True)
        as_json = json.dumps(json_native(held), sort_keys=True)
        read.append({"yaml": text, "json": as_json, "dumped": dumped})
    return {"read": read, "value": value, "blocks": blocks}


def _left(root: Path) -> dict[str, Any]:
    """The files of the memory, and what the database has."""
    memory = root / "pages" / "memory"
    files = {
        path.relative_to(root).as_posix(): path.read_bytes().decode()
        for path in sorted(memory.rglob("*"))
        if path.is_file()
    }
    with duckdb.connect(str(root / "vectors.duckdb"), read_only=True) as con:
        found = con.execute(
            "SELECT * EXCLUDE (stamped_at, metadata), metadata::VARCHAR AS metadata "
            "FROM chunks ORDER BY chunk_id"
        )
        names = [column[0] for column in found.description or []]
        rows = [dict(zip(names, row, strict=True)) for row in found.fetchall()]
        attributes = con.execute("FROM chunk_attributes ORDER BY ALL").fetchall()
        state = dict(con.execute("FROM index_state").fetchall())
    return {"files": files, "rows": rows, "attributes": attributes, "state": state}


def build_writes(out: Path) -> None:
    """A knowledge base, the calls to make on it, and what they leave.

    ``start`` must be copied to ``base`` before the calls: the database records the
    full path of its pages. The vectors are always those of ``hashing``.
    """
    folder = out / WRITES
    base = folder / "base"
    write_writable_base(base)
    with VectorStore(manifest=load_manifest(base)) as store:
        index_folder(store, base / "pages")
    shutil.copytree(base, folder / "start")
    server = serve_memory(base)
    ids: list[str] = []
    calls = []
    for tool, arguments in _writes():
        text = json.dumps(arguments)
        for number, name in enumerate(ids):
            text = text.replace(f"{{{number}}}", name)
        arguments = json.loads(text)
        now = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
        result = call_tool(server, tool, arguments)
        notes = result.get("answer", {}).get("notes", []) if tool == "remember" else []
        new = [note["id"] for note in notes if note["outcome"] == "written"]
        ids += new
        created = f"{now:%Y-%m-%dT%H:%M:%SZ}"
        if new:
            held = call_tool(server, "recall", {"ids": new})["answer"]["notes"]
            created = held[0]["created"]
        calls.append({"tool": tool, "arguments": arguments, "now": created, **result})
    _write(
        folder / "expected.json",
        {"calls": calls, "left": _left(base), "yaml": _yaml_cases()},
    )
    shutil.rmtree(base)


def _write(path: Path, content: dict[str, Any]) -> None:
    text = json.dumps(content, ensure_ascii=False, indent=1)
    path.write_text(text + "\n", encoding="utf-8")


def build(out: Path, embeddings: str = "local") -> None:
    """Write the whole set under ``out``, one folder per corpus."""
    long = Corpus(
        name=LONG,
        pages=write_long_pages(out / LONG_PAGES),
        queries=("température du relevé 12",),
    )
    twins = Corpus(
        name=TWINS,
        pages=write_twin_pages(out / TWINS_PAGES),
        queries=("when do backups run?",),
    )
    codes = Corpus(
        name=CODES,
        pages=write_code_pages(out / CODES_PAGES),
        queries=CODE_QUERIES,
    )
    write_memory_pages(out / MEMORY_PAGES)
    memory = Corpus(
        name=MEMORY,
        pages=out / MEMORY_PAGES / "pages",
        queries=MEMORY_QUERIES,
        filters=MEMORY_FILTERS,
        manifest=out / MEMORY_PAGES,
    )
    databases = {
        corpus.name: build_corpus(corpus, out, embeddings)
        for corpus in (*CORPORA, long, twins, codes, memory)
    }
    build_refused(databases[CORPORA[0].name], databases[FILTERED], out)
    build_writes(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--embeddings", default="local")
    options = parser.parse_args()
    forget_settings()
    names = [*(corpus.name for corpus in CORPORA), LONG, LONG_PAGES]
    names += [TWINS, TWINS_PAGES, CODES, CODES_PAGES]
    names += [MEMORY, MEMORY_PAGES, "refused", WRITES]
    for name in names:  # only the folders that this script writes
        shutil.rmtree(options.output / name, ignore_errors=True)
    build(options.output, options.embeddings)
    print(f"Conformance set written to {options.output}")


if __name__ == "__main__":
    main()
