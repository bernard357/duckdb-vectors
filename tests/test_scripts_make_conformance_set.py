"""Tests for the conformance set of the read-only TypeScript SDK (#173)."""

import json
import re
import sys
from pathlib import Path

import duckdb
import pytest

from duckdb_vectors import (
    EmbeddingMismatchError,
    NewerSchemaError,
    ReadOnlyDatabaseError,
    VectorStore,
    catalog,
)
from duckdb_vectors.filters import FIELDS, FilterError, compile_filters
from scripts import make_conformance_set as conformance


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("conformance")
    conformance.build(out, embeddings="hashing")
    return out


def _expected(built: Path, corpus: str) -> dict:
    return json.loads((built / corpus / "expected.json").read_text("utf-8"))


def test_the_script_ignores_the_settings_that_make_exports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Or its pages would go to the database of the person who runs ``make``."""
    other = tmp_path / "other.duckdb"
    out = tmp_path / "set"
    monkeypatch.setenv("DUCKDB_VECTORS_DATABASE", str(other))
    monkeypatch.setenv("DUCKDB_VECTORS_EMBEDDINGS", "hashing:8")
    monkeypatch.setattr(sys, "argv", ["make_conformance_set", "--output", str(out)])
    monkeypatch.setattr(
        conformance, "build", lambda out, embeddings: conformance.build_writes(out)
    )
    conformance.main()
    assert (out / conformance.WRITES / "start" / "vectors.duckdb").is_file()
    assert not other.exists()


def test_every_corpus_has_a_database_and_cases(built: Path) -> None:
    for corpus in conformance.CORPORA:
        expected = _expected(built, corpus.name)
        assert (built / corpus.name / "kb.duckdb").is_file()
        assert expected["model"] == "hashing:384"
        assert expected["cases"] and expected["documents"] and expected["reads"]


def test_the_cases_cover_questions_filters_and_languages(built: Path) -> None:
    tagged = _expected(built, "tagged")
    asked = {case["query"] for case in tagged["cases"]}
    assert "Which branch do deployments run from?" in asked
    assert len(asked) >= 14
    typed = _expected(built, "typed-metadata")["cases"]
    operators = {
        operator
        for case in typed
        for constraint in (case["filter"] or {}).values()
        if isinstance(constraint, dict)
        for operator in constraint
    }
    assert operators >= {"eq", "ne", "in", "nin", "all", "exists", "gte", "prefix"}
    skos = _expected(built, "skos")["cases"]
    assert any("under" in str(case["filter"]) for case in skos)
    assert len(_expected(built, "multilingual")["cases"]) >= 8


def test_a_case_replays_on_its_database(built: Path) -> None:
    for corpus in conformance.CORPORA:
        with VectorStore(
            db_path=str(built / corpus.name / "kb.duckdb"), embeddings="hashing"
        ) as store:
            concepts = _expected(built, corpus.name)["concepts"]
            for case in _expected(built, corpus.name)["cases"]:
                hits = store.query(
                    case["query"],
                    top_k=conformance.TOP_K,
                    filter=case["filter"],
                    fields=True,
                    concepts=concepts,
                )
                assert [hit.chunk.chunk_id for hit in hits] == [
                    result["chunk_id"] for result in case["results"]
                ]


def test_some_filters_select_and_none_is_always_empty(built: Path) -> None:
    for corpus in ("typed-metadata", "skos"):
        cases = [c for c in _expected(built, corpus)["cases"] if c["filter"]]
        assert any(case["results"] for case in cases)


def test_reads_come_from_the_stored_chunks(built: Path) -> None:
    for corpus in conformance.CORPORA:
        reads = _expected(built, corpus.name)["reads"]
        assert all(read["document"]["reassembled"] for read in reads)
        assert any(read["document"]["truncated"] for read in reads)


def test_a_document_is_longer_than_a_reading_returns(built: Path) -> None:
    """A reader with another default limit must fail on this one."""
    whole = _expected(built, conformance.LONG)["reads"][0]
    assert whole["options"] == {}
    assert whole["document"]["truncation_reason"] == "max_bytes"
    assert len(whole["document"]["text"].encode()) > 60_000


def test_two_documents_with_one_name_have_different_slugs(built: Path) -> None:
    documents = _expected(built, conformance.TWINS)["documents"]
    assert len(documents) == 2
    assert all(re.fullmatch(r"notes-[0-9a-f]{4}", slug) for slug in documents.values())


def test_the_keyword_ranking_tells_codes_apart(built: Path) -> None:
    cases = _expected(built, conformance.CODES)["cases"]
    found = {
        case["query"]: [chunk.split(".md")[0] for chunk in case["text_ranking"]]
        for case in cases
    }
    assert found["E404"] == ["gateway"]
    assert found["e500"] == ["server"]
    assert found["404"] == ["page"]
    assert found["E999"] == []
    assert found["ISO-9001"] == ["quality", "safety"]
    assert found["9001"] == ["quality"]
    assert found["v2.0.0"] == ["releases"]


@pytest.mark.requirement("176-agentic-memory", "FR-026", "FR-027", "FR-029")
def test_the_notes_are_found_by_their_attributes_and_filtered(built: Path) -> None:
    expected = _expected(built, conformance.MEMORY)
    new = "20261227-refund-delay"
    found = {
        case["query"]: case["text_ranking"]
        for case in expected["cases"]
        if case["filter"] is None
    }
    # Only the replaced note has this word.
    assert found["zorglub"] == []
    assert found["invoice-team"][0] == f"memory/2026/{new}.md:0"
    filtered = [case for case in expected["cases"] if case["filter"]]
    sizes = {json.dumps(c["filter"]): len(c["vector_ranking"]) for c in filtered}
    # The replaced note is only in the answer of the filter that asks for it.
    assert list(sizes.values()) == [1, 2, 1, 2, 2, 1, 2, 2]
    assert sizes[json.dumps({"memory.status": "superseded"})] == 1
    read = next(r for r in expected["reads"] if new in r["reference"])
    assert "## Since" in read["document"]["text"]


def test_the_files_to_refuse_are_refused_by_python(built: Path) -> None:
    refused = json.loads((built / "refused" / "expected.json").read_text("utf-8"))
    kinds = {entry["file"]: entry["error"] for entry in refused["files"]}
    assert set(kinds.values()) == {
        "model",
        "dimensions",
        "schema",
        "newer",
        "keyword-index",
        "empty",
        None,
    }
    assert kinds["newer-schema.duckdb"] == "newer"
    path = built / "refused"
    with VectorStore(
        db_path=str(path / "other-model.duckdb"), embeddings="hashing"
    ) as store:
        with pytest.raises(EmbeddingMismatchError):
            store.query("anything")
    with VectorStore(
        db_path=str(path / "newer-schema.duckdb"), embeddings="hashing"
    ) as store:
        with pytest.raises(NewerSchemaError):
            store.query("anything")
    unreadable = str(path / "unreadable-schema.duckdb")
    with VectorStore(db_path=unreadable, embeddings="hashing") as store:
        with pytest.raises(NewerSchemaError):
            store.query("anything")


@pytest.mark.parametrize("name", ["stale-keywords", "no-keywords"])
def test_a_reader_refuses_an_outdated_keyword_index(built: Path, name: str) -> None:
    path = built / "refused" / f"{name}.duckdb"
    path.chmod(0o444)
    try:
        with VectorStore(db_path=str(path), embeddings="hashing") as store:
            with pytest.raises(ReadOnlyDatabaseError):
                store.query("anything")
    finally:
        path.chmod(0o644)


def test_a_reader_accepts_a_file_without_version(built: Path) -> None:
    refused = json.loads((built / "refused" / "expected.json").read_text("utf-8"))
    (name,) = [one["file"] for one in refused["files"] if one["error"] is None]
    path = built / "refused" / name
    path.chmod(0o444)
    try:
        with VectorStore(db_path=str(path), embeddings="hashing") as store:
            assert store.query("backups")
    finally:
        path.chmod(0o644)


def test_bad_filters_are_refused_on_the_corpus_that_they_name(built: Path) -> None:
    refused = json.loads((built / "refused" / "expected.json").read_text("utf-8"))
    assert {"audiance": "staff"} in refused["filters"]
    assert {"missing": {"eq": "x"}} in refused["filters"]
    path = built / refused["filters_on"] / "kb.duckdb"
    with duckdb.connect(str(path), read_only=True) as con:
        rows = con.execute("SELECT path FROM chunk_attributes").fetchall()
        known = [path for (path,) in rows]
    for filter in refused["filters"]:
        with pytest.raises(FilterError):
            compile_filters(filter, known, fields=True)


def test_a_filter_reaches_the_built_in_field_and_the_attribute(built: Path) -> None:
    filters = [c["filter"] for c in _expected(built, "typed-metadata")["cases"]]
    names = {name for filter in filters if filter for name in filter}
    assert {"title", "$.title", "locator", "position", "indexed_at"} <= names


def test_the_attributes_are_those_that_the_mcp_tools_describe(built: Path) -> None:
    for corpus in conformance.CORPORA:
        listed = _expected(built, corpus.name)["attributes"]
        path = built / corpus.name / "kb.duckdb"
        with duckdb.connect(str(path), read_only=True) as con:
            described = catalog.describe_attributes(con)["attributes"]
        fields = [name for name in FIELDS if name != "cluster_group"]
        assert [item["name"] for item in listed[: len(fields)]] == fields
        assert {
            (item["name"], item["types"][0], item["list"])
            for item in listed[len(fields) :]
        } == {(item["name"], item["type"], item["list"]) for item in described}


@pytest.mark.requirement("203-typescript-notes", "FR-007")
def test_a_replaced_note_is_hidden_unless_a_filter_asks_for_it(built: Path) -> None:
    replaced = "memory/2026/20261226-refund-delay.md:0"
    with duckdb.connect(str(built / "memory" / "kb.duckdb"), read_only=True) as con:
        assert con.execute("SELECT 1 FROM chunks WHERE chunk_id = ?", [replaced])
    found = {
        json.dumps(case["filter"]): replaced in case["vector_ranking"]
        for case in _expected(built, "memory")["cases"]
    }
    assert found["null"] is False
    assert found[json.dumps({"memory.status": "superseded"})] is True


@pytest.mark.requirement("203-typescript-notes", "FR-012")
def test_the_calls_that_write_have_their_answers_and_what_they_leave(
    built: Path,
) -> None:
    folder = built / "writes"
    expected = _expected(built, "writes")
    assert (folder / "start" / "vectors.duckdb").is_file()
    assert not (folder / "base").exists()
    written = [c for c in expected["calls"] if c.get("answer", {}).get("written")]
    refused = [c for c in expected["calls"] if "refused" in c]
    assert len(written) >= 3
    assert len(refused) >= 9
    answers = [call["answer"] for call in expected["calls"] if "answer" in call]
    notes = [note for answer in answers for note in answer.get("notes", [])]
    # A tag that is new, and nearly another one, is told to the agent.
    assert any(note.get("close_tags") for note in notes)
    left = expected["left"]
    # A person's file keeps its comments and its values, whatever changes beside.
    side = left["files"]["pages/memory/codes.md.sidematter.yaml"]
    assert "# Kept by Ana." in side and "approved: yes" in side
    assert "status: superseded" in side
    assert left["state"]["memory_prefix"] == "file://memory/"
