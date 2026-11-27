"""Moving tags between front matter and sidematter (scripts/kb_sidematter.py)."""

import pytest

from development.curation import (
    AnswerCache,
    chunk_folder,
    read_front_matter,
    set_front_matter_key,
    split_front_matter,
    write_sidematter,
)
from development.kb_testing import fake_model
from duckdb_vectors.chunkers.sidematter import read_sidematter
from duckdb_vectors.config import Settings
from duckdb_vectors.store import VectorStore
from scripts import kb_context, kb_sidematter, kb_tags

PAGE = "deploy-runbook.md"


def _tag_in_front_matter(kb, tmp_path):
    model = fake_model()
    contexts = kb_context.contextualize_folder(
        kb, model, AnswerCache(tmp_path / "ctx", model.usage), 2, target="frontmatter"
    )
    kb_context.apply_contexts(kb, contexts, target="frontmatter")
    schema = kb_tags.discover(kb, model, ["refund for Cedar"], size=4)
    cache = AnswerCache(tmp_path / "tags", model.usage)
    tags, _ = kb_tags.tag_folder(kb, schema, model, cache, 2, target="frontmatter")
    kb_tags.apply_tags(kb, tags, ["product"], target="frontmatter")


def _chunk_view(kb):
    return [(c.chunk_id, c.text, c.metadata) for c in chunk_folder(kb)]


def _embedded(kb, tmp_path, name):
    settings = Settings(
        db_path=str(tmp_path / f"{name}.duckdb"),
        backend="hashing",
        tag_fields=["context: $.retrieval.context", "product: $.retrieval.product"],
    )
    store = VectorStore(settings=settings)
    texts = store.embedded_texts(chunk_folder(kb))
    store.close()
    return texts


def test_migration_moves_the_keys_and_keeps_every_chunk_identical(kb, tmp_path):
    _tag_in_front_matter(kb, tmp_path)
    before_chunks = _chunk_view(kb)
    before_embedded = _embedded(kb, tmp_path, "before")
    bodies = {
        p.name: split_front_matter(p.read_text("utf-8"))[1] for p in kb.glob("*.md")
    }
    report = kb_sidematter.migrate(kb)
    assert report["collisions"] == {} and report["moved"]
    for page in kb.glob("*.md"):
        front = read_front_matter(page.read_text("utf-8"))
        assert not {"retrieval", "sections", "crc"} & front.keys()
        assert split_front_matter(page.read_text("utf-8"))[1] == bodies[page.name]
    assert {"sections", "crc"} <= read_sidematter(kb / PAGE).keys()
    assert _chunk_view(kb) == before_chunks
    assert _embedded(kb, tmp_path, "after") == before_embedded


def test_migration_keeps_the_other_front_matter_keys_as_written(kb, tmp_path):
    _tag_in_front_matter(kb, tmp_path)
    page = kb / PAGE
    others = [
        line
        for line in split_front_matter(page.read_text("utf-8"))[0].splitlines()
        if line.split(":")[0] in {"title", "doc_id", "kind"}
    ]
    kb_sidematter.migrate(kb)
    front = split_front_matter(page.read_text("utf-8"))[0].splitlines()
    assert [line for line in front if line in others] == others


def test_dry_run_reports_and_writes_nothing(kb, tmp_path):
    _tag_in_front_matter(kb, tmp_path)
    before = {p.name: p.read_bytes() for p in kb.iterdir()}
    report = kb_sidematter.migrate(kb, dry_run=True)
    assert report["moved"]
    assert {p.name: p.read_bytes() for p in kb.iterdir()} == before


def test_reverse_moves_the_keys_back_and_keeps_other_sidematter_keys(kb, tmp_path):
    _tag_in_front_matter(kb, tmp_path)
    original = {p.name: p.read_text("utf-8") for p in kb.glob("*.md")}
    before_chunks = _chunk_view(kb)
    kb_sidematter.migrate(kb)
    write_sidematter(kb / PAGE, {"owner": "platform"})
    report = kb_sidematter.migrate(kb, reverse=True)
    assert report["collisions"] == {}
    assert read_sidematter(kb / PAGE) == {"owner": "platform"}
    assert not (kb / "pricing.md.sidematter.yaml").exists()
    for page in kb.glob("*.md"):
        assert read_front_matter(page.read_text("utf-8")).keys() == (
            read_front_matter(original[page.name]).keys()
        )
    assert [c[:2] for c in _chunk_view(kb)] == [c[:2] for c in before_chunks]


def test_a_collision_is_reported_and_leaves_the_page_unchanged(kb, tmp_path):
    _tag_in_front_matter(kb, tmp_path)
    page = kb / PAGE
    write_sidematter(page, {"retrieval": {"product": "Beacon"}})
    before = page.read_bytes()
    other = (kb / "pricing.md").read_bytes()
    report = kb_sidematter.migrate(kb)
    assert report["collisions"] == {PAGE: ["retrieval.product"]}
    assert page.read_bytes() == before
    assert read_sidematter(page) == {"retrieval": {"product": "Beacon"}}
    assert (kb / "pricing.md").read_bytes() != other  # the others still moved


def test_keys_merge_into_an_existing_sidematter(kb, tmp_path):
    _tag_in_front_matter(kb, tmp_path)
    page = kb / PAGE
    write_sidematter(page, {"owner": "platform", "retrieval": {"kind": "runbook"}})
    kb_sidematter.migrate(kb)
    side = read_sidematter(page)
    assert side["owner"] == "platform"
    assert side["retrieval"] == {"kind": "runbook", "product": "Cedar"}


def test_main_exits_non_zero_on_a_collision(kb, tmp_path, capsys):
    _tag_in_front_matter(kb, tmp_path)
    page = kb / PAGE
    write_sidematter(page, {"crc": "00000000"})
    assert kb_sidematter.main([str(kb)]) == 1
    assert f"collision, page left unchanged: {PAGE}: crc" in capsys.readouterr().out


@pytest.mark.parametrize("flag", [[], ["--dry-run"]])
def test_main_runs_on_a_page_without_tags(kb, flag):
    page = kb / PAGE
    page.write_text(set_front_matter_key(page.read_text("utf-8"), "retrieval", None))
    assert kb_sidematter.main([str(kb), *flag]) == 0
