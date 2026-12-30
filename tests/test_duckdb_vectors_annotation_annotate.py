"""Section contexts (``duckdb-vectors annotate``), with a scripted model."""

import gzip
import json

import pytest
import yaml
from typer.testing import CliRunner

from development.kb_testing import TAGGED as FIXTURES
from development.kb_testing import ScriptedEngine, fake_model
from duckdb_vectors.annotation import annotate as kb_context
from duckdb_vectors.annotation.documents import (
    documents,
    file_crc,
    page_crc,
    read_front_matter,
    read_target,
    set_front_matter_key,
    write_sidematter,
)
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.chunkers.sidematter import read_sidematter, sidematter_path
from duckdb_vectors.cli import app
from duckdb_vectors.evaluation.support import chunk_folder
from duckdb_vectors.generation import AnswerCache, Model
from duckdb_vectors.indexing import WalkRules
from duckdb_vectors.locator import local_path
from duckdb_vectors.tagging import parse_tag_fields, project_many


def test_annotate_writes_section_contexts_that_the_projection_reads(kb, tmp_path):
    model = fake_model()
    cache = AnswerCache(tmp_path / "cache", model.usage)
    contexts = kb_context.contextualize_folder(kb, model, cache, workers=2)
    calls = model.usage.calls
    assert calls == sum(len(page) for page in contexts.values())
    assert kb_context.apply_contexts(kb, contexts, target="frontmatter") == len(
        contexts
    )
    # A second run is served from the cache and changes nothing.
    again = kb_context.contextualize_folder(kb, model, cache, workers=2, force=True)
    assert again == contexts and model.usage.calls == calls
    assert kb_context.apply_contexts(kb, again, target="frontmatter") == 0
    chunks = chunk_folder(kb)
    tags = project_many(
        [c.metadata for c in chunks], parse_tag_fields(["context: $.context"])
    )
    assert all(t and t[0][1].startswith("Context about") for t in tags)
    for chunk in chunks:
        assert "sections" not in chunk.metadata


def test_annotate_keeps_other_section_metadata():
    front = {
        "sections": {"a": {"owner": "bob", "context": "old", "retrieval": {"x": 1}}}
    }
    merged = kb_context.merge_sections(front, {"a": "new", "b": "other"})
    assert merged == {
        "a": {"owner": "bob", "retrieval": {"x": 1}, "context": "new"},
        "b": {"context": "other"},
    }


def test_annotate_sections_match_the_chunker():
    text = (FIXTURES / "rotate-keys.md").read_text(encoding="utf-8")
    sections = kb_context.page_sections(MarkdownChunker(), text)
    paths = {c.metadata["section_path"] for c in MarkdownChunker().chunk(text, "x")}
    assert set(sections) == paths


def test_annotate_window_keeps_the_opening_and_the_neighbourhood():
    ordered = [f"section {i} " + "x" * 300 for i in range(10)]
    document = "OPENING " + "\n\n".join(ordered)
    text = kb_context.window(document, ordered, 5, 800)
    assert text.startswith("OPENING")
    assert "section 5" in text and "section 9" not in text
    assert len(text) < 900


def test_annotate_replaces_a_legacy_context_under_llm_or_retrieval():
    front = {
        "sections": {
            "a": {"llm": {"context": "old"}},
            "b": {"llm": {"context": "old", "note": "kept"}},
            "c": {"retrieval": {"context": "old", "product": "kept"}},
        }
    }
    merged = kb_context.merge_sections(front, {"a": "new", "b": "new", "c": "new"})
    assert merged == {
        "a": {"context": "new"},
        "b": {"llm": {"note": "kept"}, "context": "new"},
        "c": {"retrieval": {"product": "kept"}, "context": "new"},
    }


def test_annotate_applies_a_pack_without_a_model(kb, tmp_path):
    model = fake_model()
    cache = AnswerCache(tmp_path / "cache", model.usage)
    contexts = kb_context.contextualize_folder(kb, model, cache, workers=2)
    pack = tmp_path / "pack.json.gz"
    pack.write_bytes(gzip.compress(json.dumps({"contexts": contexts}).encode()))
    work = tmp_path / "work"
    args = ["annotate", "--from-pack", str(pack)]
    assert cli(kb, work, *args).exit_code == 0
    assert json.loads((work / "context-report.json").read_text())["pages_changed"]
    tags = project_many(
        [c.metadata for c in chunk_folder(kb)],
        parse_tag_fields(["context: $.context"]),
    )
    assert all(t and t[0][1].startswith("Context about") for t in tags)
    # A pack that names a section the pages do not have writes nothing.
    page = next(iter(contexts))
    contexts[page]["no-such-section"] = "stale"
    pack.write_bytes(gzip.compress(json.dumps({"contexts": contexts}).encode()))
    assert cli(kb, work, *args).exit_code == 1


def test_annotate_applies_a_pack_whose_keys_are_slug_variants(tmp_path):
    kb = tmp_path / "kb"
    (kb / "src").mkdir(parents=True)
    page = kb / "src" / "clipboard.rs.md"
    page.write_text("# clipboard.rs\n\n## clipboard.rs part 0\n\nuse log;\n")
    pack = tmp_path / "pack.json"
    dashed = {"src/clipboard.rs.md": {"clipboard-rs/clipboard-rs-part-0": "Imports."}}
    pack.write_text(json.dumps({"contexts": dashed}))
    work = tmp_path / "work"
    assert cli(kb, work, "annotate", "--from-pack", str(pack)).exit_code == 0
    # The context is written under the section path of the chunker.
    sections = read_sidematter(page)["sections"]
    assert sections["clipboard.rs/clipboard.rs-part-0"]["context"] == "Imports."
    assert "clipboard-rs/clipboard-rs-part-0" not in sections


runner = CliRunner()


def cli(kb, work, *args):
    """Run the command on ``kb`` with a manifest that uses the fake model."""
    (kb / ".duckdb-vectors.yaml").write_text(
        f"pages: .\nwork: {work}\nannotation:\n  model: fake\n"
    )
    return runner.invoke(app, ["--manifest", str(kb), *args])


TARGETS = ["sidematter", "frontmatter"]


def _run(kb, tmp_path, name, target="sidematter", **options):
    model = fake_model()
    cache = AnswerCache(tmp_path / name, model.usage)
    contexts = kb_context.contextualize_folder(
        kb, model, cache, workers=2, target=target, **options
    )
    kb_context.apply_contexts(kb, contexts, target=target)
    return contexts, model.usage.calls


def _snapshot(kb):
    return {p.name: p.read_bytes() for p in sorted(kb.iterdir())}


@pytest.mark.parametrize("target", TARGETS)
def test_annotate_writes_the_crc_and_skips_unchanged_pages(kb, tmp_path, target):
    contexts, calls = _run(kb, tmp_path, "one", target)
    assert contexts and calls
    for name in contexts:
        text = (kb / name).read_text(encoding="utf-8")
        assert read_target(kb / name, target)["crc"] == page_crc(text)
    before = _snapshot(kb)
    again, calls = _run(kb, tmp_path, "two", target)
    assert again == {} and calls == 0
    assert _snapshot(kb) == before
    forced, calls = _run(kb, tmp_path, "three", target, force=True)
    assert set(forced) == set(contexts) and calls


@pytest.mark.parametrize("target", TARGETS)
def test_annotate_regenerates_an_edited_page_and_updates_its_crc(kb, tmp_path, target):
    _run(kb, tmp_path, "one", target)
    page = kb / "deploy-runbook.md"
    old = read_target(page, target)["crc"]
    page.write_text(page.read_text("utf-8") + "\nA new paragraph.\n", "utf-8")
    again, _ = _run(kb, tmp_path, "two", target)
    assert list(again) == ["deploy-runbook.md"]
    assert read_target(page, target)["crc"] != old


@pytest.mark.parametrize("target", TARGETS)
def test_annotate_a_page_without_crc_is_tagged_and_gains_one(kb, tmp_path, target):
    _run(kb, tmp_path, "one", target)
    page = kb / "deploy-runbook.md"
    _drop_key(page, target, "crc")
    again, _ = _run(kb, tmp_path, "two", target)
    assert list(again) == ["deploy-runbook.md"]
    assert "crc" in read_target(page, target)


@pytest.mark.parametrize("target", TARGETS)
def test_annotate_a_matching_crc_with_a_missing_context_is_not_skipped(
    kb, tmp_path, target
):
    _run(kb, tmp_path, "one", target)
    page = kb / "deploy-runbook.md"
    _drop_key(page, target, "sections")
    again, _ = _run(kb, tmp_path, "two", target)
    assert list(again) == ["deploy-runbook.md"]


def _drop_key(page, target, key):
    if target == "sidematter":
        write_sidematter(page, {key: None})
    else:
        page.write_text(set_front_matter_key(page.read_text("utf-8"), key, None))


def test_annotate_writes_the_sidematter_by_default_and_leaves_the_page(kb, tmp_path):
    page = kb / "deploy-runbook.md"
    before = page.read_bytes()
    _run(kb, tmp_path, "one")
    assert page.read_bytes() == before
    side = read_sidematter(page)
    assert set(side) == {"sections", "crc"}
    assert (kb / "deploy-runbook.md.sidematter.yaml").is_file()
    assert (
        read_front_matter(before.decode()).keys()
        == read_front_matter(page.read_text("utf-8")).keys()
    )


def test_annotate_to_front_matter_creates_no_sidematter(kb, tmp_path):
    _run(kb, tmp_path, "one", "frontmatter")
    assert not list(kb.glob("*.sidematter.yaml"))


def test_annotate_touches_only_its_own_keys_in_the_sidematter(kb, tmp_path):
    page = kb / "deploy-runbook.md"
    write_sidematter(page, {"owner": "platform"})
    _run(kb, tmp_path, "one")
    side = read_sidematter(page)
    assert side["owner"] == "platform" and "sections" in side


@pytest.mark.parametrize("target", TARGETS)
def test_annotate_pack_does_not_write_the_crc(kb, tmp_path, target):
    work = tmp_path / "work"
    argv = ["annotate", "--write-to", target]
    pack = tmp_path / "pack.json"
    contexts = kb_context.contextualize_folder(
        kb, fake_model(), AnswerCache(tmp_path / "c", fake_model().usage)
    )
    pack.write_text(json.dumps({"contexts": contexts}))
    assert cli(kb, work, *argv, "--from-pack", str(pack)).exit_code == 0
    meta = read_target(kb / "deploy-runbook.md", target)
    assert "crc" not in meta and "sections" in meta


@pytest.mark.parametrize("target", TARGETS)
def test_annotate_check_lists_pages_without_a_current_crc(kb, tmp_path, target):
    work = tmp_path / "w"
    argv = ["annotate", "--check", "--write-to", target]
    result = cli(kb, work, *argv)
    assert result.exit_code == 1
    assert "deploy-runbook.md" in result.stdout
    assert cli(kb, work, "annotate", "--write-to", target).exit_code == 0
    assert cli(kb, work, *argv).exit_code == 0
    page = kb / "deploy-runbook.md"
    page.write_text(page.read_text("utf-8") + "\nEdited.\n", "utf-8")
    result = cli(kb, work, *argv)
    assert result.exit_code == 1
    assert result.stdout.strip().endswith("deploy-runbook.md")


PDF = "annual-report.pdf"


def test_annotate_writes_one_context_per_pdf_page_in_the_sidematter(kb_pdf, tmp_path):
    before = (kb_pdf / PDF).read_bytes()
    contexts, calls = _run(kb_pdf, tmp_path, "one")
    assert list(contexts[PDF]) == ["1", "2", "3"] and calls == 3
    side = read_sidematter(kb_pdf / PDF)
    assert set(side) == {"pages", "crc"}
    assert side["crc"] == file_crc(kb_pdf / PDF)
    assert side["pages"][2]["context"] == contexts[PDF]["2"]
    assert (kb_pdf / PDF).read_bytes() == before
    expected = (kb_pdf / "annual-report.pdf.expected.yaml").read_text("utf-8")
    expected = yaml.safe_load(expected)
    assert side["pages"] == expected["pages"] and side["crc"] == expected["crc"]


def test_annotate_pdf_contexts_are_indexed_as_page_tags(kb_pdf, tmp_path):
    _run(kb_pdf, tmp_path, "one")
    chunks = [
        chunk for chunk in chunk_folder(kb_pdf) if local_path(chunk.locator) == PDF
    ]
    tags = project_many(
        [c.metadata for c in chunks], parse_tag_fields(["context: $.context"])
    )
    assert chunks and all(t and t[0][1].startswith("Context about") for t in tags)


def test_annotate_pdf_goes_to_the_sidematter_even_for_frontmatter(kb_pdf, tmp_path):
    _run(kb_pdf, tmp_path, "one", "frontmatter")
    assert set(read_sidematter(kb_pdf / PDF)) == {"pages", "crc"}


def test_annotate_pdf_reuses_the_cache_and_skips_a_matching_crc(kb_pdf, tmp_path):
    _run(kb_pdf, tmp_path, "one")
    before = _snapshot(kb_pdf)
    again, calls = _run(kb_pdf, tmp_path, "two")
    assert again == {} and calls == 0
    assert _snapshot(kb_pdf) == before
    forced, calls = _run(kb_pdf, tmp_path, "one", force=True)  # same cache
    assert list(forced) == [PDF] and calls == 0


def test_annotate_an_edited_pdf_regenerates_and_updates_its_crc(kb_pdf, tmp_path):
    _run(kb_pdf, tmp_path, "one")
    old = read_sidematter(kb_pdf / PDF)["crc"]
    with (kb_pdf / PDF).open("ab") as handle:
        handle.write(b"\n% edited\n")
    again, _ = _run(kb_pdf, tmp_path, "two")
    assert list(again) == [PDF]
    assert read_sidematter(kb_pdf / PDF)["crc"] != old
    assert kb_context.stale_pages(kb_pdf) == []


def test_annotate_a_pdf_with_a_page_missing_a_context_is_not_skipped(kb_pdf, tmp_path):
    _run(kb_pdf, tmp_path, "one")
    side = read_sidematter(kb_pdf / PDF)
    del side["pages"][2]
    write_sidematter(kb_pdf / PDF, {"pages": side["pages"]})
    again, _ = _run(kb_pdf, tmp_path, "two")
    assert list(again) == [PDF]


def test_annotate_pdf_window_bounds_the_document_the_model_sees(kb_pdf, tmp_path):
    seen = []

    def invoke(system, blocks, max_tokens):
        seen.append(len(blocks[0]["text"]))
        return "A context"

    model = Model("fake", engine=ScriptedEngine(invoke))
    cache = AnswerCache(tmp_path / "cache", model.usage)
    kb_context.contextualize_folder(kb_pdf, model, cache, workers=1)
    whole = max(seen)
    seen.clear()
    cache = AnswerCache(tmp_path / "cache2", model.usage)
    kb_context.contextualize_folder(
        kb_pdf, model, cache, workers=1, max_document_chars=200
    )
    assert len(seen) == 3 and max(seen) < whole


def test_annotate_pdf_check_lists_a_pdf_without_crc(kb_pdf, tmp_path):
    assert kb_context.stale_pages(kb_pdf) == [PDF]
    _run(kb_pdf, tmp_path, "one")
    assert kb_context.stale_pages(kb_pdf) == []


def test_annotate_pdf_pack_is_applied_without_crc_and_checks_pages(kb_pdf, tmp_path):
    contexts, _ = _run(kb_pdf, tmp_path, "one")
    pack = tmp_path / "contexts.json"
    pack.write_text(json.dumps({"contexts": contexts}))
    write_sidematter(kb_pdf / PDF, {"pages": None, "crc": None})
    work = tmp_path / "work"
    args = ["annotate", "--from-pack", str(pack)]
    assert cli(kb_pdf, work, *args).exit_code == 0
    side = read_sidematter(kb_pdf / PDF)
    assert set(side) == {"pages"} and set(side["pages"]) == {1, 2, 3}
    contexts[PDF]["9"] = "no such page"
    pack.write_text(json.dumps({"contexts": contexts}))
    assert cli(kb_pdf, work, *args).exit_code == 1


FOOTNOTES = FIXTURES.parent / "markdown" / "footnotes.md"


def test_annotate_writes_contexts_for_the_sections_of_the_index(tmp_path):
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "footnotes.md").write_text(
        FOOTNOTES.read_text(encoding="utf-8"), encoding="utf-8"
    )
    model = fake_model()
    cache = AnswerCache(tmp_path / "cache", model.usage)
    contexts = kb_context.contextualize_folder(
        pages, model, cache, workers=1, chunking={"max_depth": 3}
    )
    sections = set(contexts["footnotes.md"])
    assert "footnote-edge-cases/notes" in sections
    chunks = chunk_folder(pages, "composite")
    assert sections == {c.metadata["section_path"] for c in chunks}


def _drop_attributes(page):
    side = read_sidematter(page)
    for entry in side.get("sections", {}).values():
        entry.pop("breadcrumbs", None)
        entry.pop("notes", None)
    sidematter_path(page).write_text(yaml.safe_dump(side), encoding="utf-8")


def test_annotate_refreshes_breadcrumbs_with_current_contexts_and_a_pack(kb, tmp_path):
    work = tmp_path / "w"
    page = kb / "deploy-runbook.md"
    assert cli(kb, work, "annotate").exit_code == 0
    sections = read_sidematter(page)["sections"]
    assert all(entry.get("breadcrumbs") for entry in sections.values())
    _drop_attributes(page)
    result = cli(kb, work, "annotate", "--check")
    assert result.exit_code == 1 and "deploy-runbook.md" in result.stdout
    assert cli(kb, work, "annotate").exit_code == 0
    assert read_sidematter(page)["sections"] == sections
    assert cli(kb, work, "annotate", "--check").exit_code == 0
    _drop_attributes(page)
    pack = work / "contexts.json"
    assert cli(kb, work, "annotate", "--from-pack", str(pack)).exit_code == 0
    assert read_sidematter(page)["sections"] == sections


def test_stale_pages_names_a_page_of_a_subfolder_with_a_slash(tmp_path):
    """Stale entries use ``/`` on every system, Windows included (#111)."""
    page = tmp_path / "sub" / "page.md"
    page.parent.mkdir()
    page.write_text("# Page\n\nNo context yet.\n", encoding="utf-8")
    assert kb_context.stale_pages(tmp_path) == ["sub/page.md"]


def _no_model() -> Model:
    def refuse(system, blocks, max_tokens):
        raise AssertionError("the model was called")

    return Model("fake", engine=ScriptedEngine(refuse))


def _to_legacy(entries: dict, product: str | None = None) -> None:
    for entry in entries.values():
        entry["retrieval"] = {"context": entry.pop("context")}
    if product:
        next(iter(entries.values()))["retrieval"]["product"] = product


@pytest.mark.parametrize("target", TARGETS)
def test_annotate_moves_legacy_contexts_without_a_model_call(kb, tmp_path, target):
    contexts, _ = _run(kb, tmp_path, "one", target)
    page = kb / "deploy-runbook.md"
    if target == "sidematter":
        side = read_sidematter(page)
        _to_legacy(side["sections"], "x")
        write_sidematter(page, side)
    else:
        text = page.read_text("utf-8")
        sections = read_front_matter(text)["sections"]
        _to_legacy(sections, "x")
        page.write_text(set_front_matter_key(text, "sections", sections), "utf-8")
    report = kb_context.annotate(
        kb, tmp_path / "work", _no_model(), workers=2, write_to=target
    )
    assert report["contexts_migrated"] == 1
    sections = read_target(page, target)["sections"]
    first, *others = sections.values()
    assert first["retrieval"] == {"product": "x"}
    assert all("retrieval" not in entry for entry in others)
    assert {p: e["context"] for p, e in sections.items()} == contexts[page.name]


def test_the_check_lists_a_page_with_a_legacy_context(kb, tmp_path):
    _run(kb, tmp_path, "one")
    kb_context.annotate_derived(kb, tmp_path / "work")
    assert kb_context.stale_derived(kb) == []
    page = kb / "deploy-runbook.md"
    side = read_sidematter(page)
    _to_legacy(side["sections"])
    write_sidematter(page, side)
    assert kb_context.stale_derived(kb) == [page.name]


def test_annotate_moves_legacy_pdf_contexts_without_a_model_call(kb_pdf, tmp_path):
    contexts, _ = _run(kb_pdf, tmp_path, "one")
    side = read_sidematter(kb_pdf / PDF)
    _to_legacy(side["pages"])
    write_sidematter(kb_pdf / PDF, side)
    report = kb_context.annotate(kb_pdf, tmp_path / "work", _no_model())
    assert report["contexts_migrated"] == 1
    pages = read_sidematter(kb_pdf / PDF)["pages"]
    assert {str(n): e for n, e in pages.items()} == {
        n: {"context": c} for n, c in contexts[PDF].items()
    }


SHORT = (
    "Please situate this chunk in five words.\n\n"
    "<document>\n{document}\n</document>\n\n"
    "<chunk>\n{chunk}\n</chunk>"
)


def test_the_page_is_a_cached_prefix_for_any_prompt_that_puts_it_first():
    from duckdb_vectors.generation.prompts import custom_prompt

    default = kb_context.blocks_for("THE PAGE", "THE SECTION")
    assert default[0]["text"].endswith("THE PAGE\n</document>")
    assert default[1] == {"cachePoint": {"type": "default"}}
    assert default[2]["text"].startswith("Here is the chunk we want to situate")
    prompt = custom_prompt("generate-section-context", SHORT, "contextual-header")
    blocks = kb_context.blocks_for("A\n\nB", "C", prompt)
    assert (
        blocks[0]["text"]
        == "Please situate this chunk in five words.\n\n<document>\nA\n\nB\n</document>"
    )
    assert blocks[2]["text"] == "<chunk>\nC\n</chunk>"


def test_annotate_with_a_custom_prompt_calls_the_model_again(kb, tmp_path):
    from duckdb_vectors.generation.prompts import custom_prompt, load_prompt

    model = fake_model()
    cache = AnswerCache(tmp_path / "cache", model.usage)
    first = kb_context.contextualize_folder(kb, model, cache, workers=2)
    calls = model.usage.calls
    default_text = custom_prompt(
        "generate-section-context",
        load_prompt("contextual-header").user,
        "contextual-header",
    )
    again = kb_context.contextualize_folder(
        kb, model, cache, workers=2, force=True, prompt=default_text
    )
    assert again == first and model.usage.calls == calls
    short = custom_prompt("generate-section-context", SHORT, "contextual-header")
    kb_context.contextualize_folder(
        kb, model, cache, workers=2, force=True, prompt=short
    )
    assert model.usage.calls == 2 * calls


def test_the_report_names_the_prompt_that_wrote_the_contexts(kb, tmp_path):
    work = tmp_path / "work"
    (kb / "short.md.txt").write_text(SHORT, encoding="utf-8")
    (kb / ".duckdb-vectors.yaml").write_text(
        f"pages: .\nwork: {work}\nannotation:\n  model: fake\n"
        "prompts:\n  generate-section-context: short.md.txt\n"
    )
    result = runner.invoke(app, ["--manifest", str(kb), "annotate"])
    assert result.exit_code == 0, result.output
    report = json.loads((work / "context-report.json").read_text())
    assert report["prompt"].startswith("generate-section-context@")


# The files of annotate are those of index (#187)


@pytest.mark.requirement("141-repository-as-corpus", "FR-017")
@pytest.mark.parametrize("folder", [".vitepress", "archive", "node_modules"])
def test_annotate_leaves_a_page_that_is_not_indexed_alone(tmp_path, folder):
    kb = tmp_path / "kb"
    (kb / folder).mkdir(parents=True)
    (kb / "a.md").write_text("# A\n\nThe policy of refunds.\n")
    left_out = kb / folder / "b.md"
    left_out.write_text("# B\n\nAn old policy.\n")
    write_sidematter(left_out, {"crc": "stale", "owner": "bob"})
    before = _snapshot(kb / folder)
    manifest = kb / ".duckdb-vectors.yaml"
    manifest.write_text(
        f"pages: .\nwork: {tmp_path / 'work'}\nembeddings: hashing\n"
        "annotation: {model: fake}\nindexing: {ignore: [archive/]}\n"
    )
    run = ["--manifest", str(kb)]
    result = runner.invoke(app, [*run, "annotate"])
    assert result.exit_code == 0, result.output
    contexts = json.loads((tmp_path / "work" / "contexts.json").read_text())
    assert list(contexts["contexts"]) == ["a.md"]
    assert _snapshot(kb / folder) == before
    checked = runner.invoke(app, [*run, "annotate", "--check"])
    assert checked.exit_code == 0, checked.output
    # Naming the folder brings it back, for the two commands alike.
    named = {"archive": "ignore: ['!archive/']"}.get(folder, f"include: [{folder}/]")
    manifest.write_text(manifest.read_text().replace("ignore: [archive/]", named))
    checked = runner.invoke(app, [*run, "annotate", "--check"])
    assert f"{folder}/b.md" in checked.output


@pytest.mark.requirement("141-repository-as-corpus", "FR-017")
@pytest.mark.parametrize("recursive", [True, False])
def test_annotate_reads_the_pages_that_index_keeps(tmp_path, recursive):
    names = ["a.md", "s/b.md", "s/.x/c.md", ".y/d.md", "dist/e.md", "f.txt", "h.md"]
    for name in names:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(f"# {name}\n\nBody.\n")
    (tmp_path / "h.md").write_bytes(b"# H\0")
    rules = WalkRules(include=(".y/",), ignore=("dist",))
    indexed = resolve_chunker("composite")
    indexed.configure(rules)
    kept = [
        path
        for path in indexed.files(tmp_path, recursive)
        if path.suffix in (".md", ".pdf")
    ]
    assert documents(tmp_path, rules=rules, recursive=recursive) == kept
    assert len(kept) == (3 if recursive else 1)
