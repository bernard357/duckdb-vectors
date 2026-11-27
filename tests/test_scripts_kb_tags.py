"""Derived page tags (scripts/kb_tags.py), with a scripted model."""

import pytest

from development.curation import (
    AnswerCache,
    page_crc,
    read_front_matter,
    read_target,
    set_front_matter_key,
    write_sidematter,
)
from development.kb_testing import fake_model
from duckdb_vectors.chunkers.sidematter import read_sidematter
from scripts import (
    kb_tags,
)


def test_kb_tags_discovers_cleans_tags_twice_and_applies(kb, tmp_path):
    model = fake_model()
    schema = kb_tags.discover(kb, model, ["refund for Cedar"], size=4)
    product = schema.fields[0]
    assert product.values == ["Beacon", "Cedar"]
    assert schema.removed_values == {"product": ["Other"]}
    cache = AnswerCache(tmp_path / "cache", model.usage)
    tags, agreement = kb_tags.tag_folder(kb, schema, model, cache, workers=2)
    assert agreement["product"] == 1.0
    assert agreement["mood"] == 0.0  # the two passes disagree on every page
    assert all(values["mood"] is None for values in tags.values())
    changed = kb_tags.apply_tags(kb, tags, ["product"], target="frontmatter")
    assert changed == len(tags)  # every tagged page gains its crc
    front = read_front_matter((kb / "deploy-runbook.md").read_text("utf-8"))
    assert front["retrieval"] == {"product": "Cedar"}
    assert len(kb_tags.review_rows(tags, ["product"])) == len(tags)


def test_kb_tags_existing_fields_skip_reserved_keys(kb):
    fields = kb_tags.existing_fields(kb_tags.pages(kb))
    assert "title" in fields and "retrieval" not in fields and "sections" not in fields


def test_kb_tags_clean_value_rejects_sentinels_and_long_free_text():
    field = kb_tags.Field(name="x", description="", values="free")
    assert kb_tags.clean_value(field, "Other") is None
    assert kb_tags.clean_value(field, "a b c d e") is None
    assert kb_tags.clean_value(field, "Cedar") == "Cedar"


def test_kb_tags_apply_moves_legacy_fields_and_keeps_the_rest(kb, caplog):
    page = kb / "deploy-runbook.md"
    text = page.read_text(encoding="utf-8")
    text = set_front_matter_key(text, "llm", {"product": "Beacon", "mine": "x"})
    page.write_text(text, encoding="utf-8")
    assert "llm" not in kb_tags.existing_fields(kb_tags.pages(kb))
    assert "legacy 'llm' key" in caplog.text
    kb_tags.apply_tags(
        kb,
        {"deploy-runbook.md": {"product": "Cedar"}},
        ["product"],
        target="frontmatter",
    )
    front = read_front_matter(page.read_text(encoding="utf-8"))
    assert front["retrieval"] == {"product": "Cedar"}
    assert front["llm"] == {"mine": "x"}
    kb_tags.apply_tags(
        kb, {"deploy-runbook.md": {"mine": "y"}}, ["mine"], target="frontmatter"
    )
    front = read_front_matter(page.read_text(encoding="utf-8"))
    assert "llm" not in front
    assert front["retrieval"] == {"product": "Cedar", "mine": "y"}


TARGETS = ["sidematter", "frontmatter"]


def _tag_and_apply(kb, tmp_path, target="sidematter", force=False):
    model = fake_model()
    schema = kb_tags.discover(kb, model, ["refund for Cedar"], size=4)
    cache = AnswerCache(tmp_path / f"cache-{force}-{len(list(tmp_path.iterdir()))}")
    tags, _ = kb_tags.tag_folder(
        kb, schema, model, cache, workers=2, force=force, target=target
    )
    kb_tags.apply_tags(kb, tags, ["product"], target=target)
    return schema, model, cache, tags


def _drop_key(page, target, key):
    if target == "sidematter":
        write_sidematter(page, {key: None})
    else:
        page.write_text(set_front_matter_key(page.read_text("utf-8"), key, None))


@pytest.mark.parametrize("target", TARGETS)
def test_kb_tags_writes_the_crc_and_skips_unchanged_pages(kb, tmp_path, target):
    schema, model, cache, tags = _tag_and_apply(kb, tmp_path, target)
    assert tags
    for name in tags:
        text = (kb / name).read_text(encoding="utf-8")
        assert read_target(kb / name, target)["crc"] == page_crc(text)
    page = kb / "deploy-runbook.md"
    before = [p.read_bytes() for p in sorted(kb.iterdir())]
    again, _ = kb_tags.tag_folder(kb, schema, model, cache, workers=2, target=target)
    assert "deploy-runbook.md" not in again  # tagged, crc matches
    kb_tags.apply_tags(kb, again, ["product"], target=target)
    assert [p.read_bytes() for p in sorted(kb.iterdir())] == before  # tags kept
    forced, _ = kb_tags.tag_folder(
        kb, schema, model, cache, workers=2, force=True, target=target
    )
    assert page.name in forced


@pytest.mark.parametrize("target", TARGETS)
def test_kb_tags_retags_an_edited_page_and_updates_its_crc(kb, tmp_path, target):
    schema, model, cache, _ = _tag_and_apply(kb, tmp_path, target)
    page = kb / "deploy-runbook.md"
    old = read_target(page, target)["crc"]
    page.write_text(page.read_text("utf-8") + "\nA new paragraph.\n", "utf-8")
    again, _ = kb_tags.tag_folder(kb, schema, model, cache, workers=2, target=target)
    assert list(again) == ["deploy-runbook.md"]
    kb_tags.apply_tags(kb, again, ["product"], target=target)
    assert read_target(page, target)["crc"] != old


@pytest.mark.parametrize("target", TARGETS)
def test_kb_tags_a_matching_crc_without_tags_is_not_skipped(kb, tmp_path, target):
    schema, model, cache, _ = _tag_and_apply(kb, tmp_path, target)
    _drop_key(kb / "deploy-runbook.md", target, "retrieval")
    again, _ = kb_tags.tag_folder(kb, schema, model, cache, workers=2, target=target)
    assert "deploy-runbook.md" in again


def test_kb_tags_crc_is_not_a_native_field(kb, tmp_path):
    _tag_and_apply(kb, tmp_path, "frontmatter")
    assert "crc" not in kb_tags.existing_fields(kb_tags.pages(kb))


def test_kb_tags_writes_the_sidematter_by_default_and_leaves_the_page(kb, tmp_path):
    page = kb / "deploy-runbook.md"
    before = page.read_bytes()
    write_sidematter(page, {"owner": "platform"})
    _tag_and_apply(kb, tmp_path)
    assert page.read_bytes() == before
    side = read_sidematter(page)
    assert side["retrieval"] == {"product": "Cedar"}
    assert side["owner"] == "platform"  # a key that is not its own is kept


def test_kb_tags_to_front_matter_creates_no_sidematter(kb, tmp_path):
    _tag_and_apply(kb, tmp_path, "frontmatter")
    assert not list(kb.glob("*.sidematter.yaml"))
