"""Chunking profile and strategy prototypes of #104 (scripts/benchmark_chunking_*)."""

import shutil
from collections import Counter
from pathlib import Path

import pytest

from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.evaluation.support import chunk_folder
from scripts import benchmark_chunking_profile as profile
from scripts import benchmark_chunking_strategies as strategies

DEEP = Path(__file__).parent.parent / "fixtures" / "markdown" / "deep-headings.md"
NOTES = DEEP.with_name("footnotes.md")
PROTOTYPES = [
    "adaptive:budget=200,min_words=40",
    "paragraph:budget=150",
    "breakpoint:budget=200,min_words=30",
    "parent:child_words=80",
]


@pytest.fixture(scope="module")
def page() -> str:
    return DEEP.read_text(encoding="utf-8")


def _chunks(spec: str, text: str) -> list:
    return strategies.chunker_from_spec(spec).chunk(text, "deep-headings.md")


def _words(texts) -> Counter:
    return Counter(word for text in texts for word in text.split())


# Profile


def test_profile_skips_headings_inside_fences(page):
    result = profile.profile_text(page, "deep-headings.md")

    assert [item.line for item in result.fenced_headings] == [16, 17]
    assert all(item.text.startswith("# ") for item in result.fenced_headings)
    assert 1 not in profile.summarize(result)


def test_profile_counts_each_level_and_its_sub_sections(page):
    result = profile.profile_text(page)
    summary = profile.summarize(result)

    assert {level: row["count"] for level, row in summary.items()} == {
        2: 3,
        3: 2,
        4: 1,
        5: 5,
    }
    by_title = {section.title: section for section in result.sections}
    introduction = by_title["Introduction"]
    skipped = by_title["Skipped level"]
    assert introduction.total_words == introduction.own_words + skipped.own_words
    assert skipped.fenced_words > 0
    assert by_title["Long section"].own_words > profile.LARGE_WORDS
    assert summary[5]["under_50"] == 1.0


def test_profile_walks_folders(tmp_path, page):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "page.md").write_text(page, encoding="utf-8")

    result = profile.profile_paths([tmp_path])

    assert {section.source for section in result.sections} == {"a/page.md"}
    assert "| H5 | 5 |" in profile.render(result)


# Prototypes


@pytest.mark.parametrize("spec", PROTOTYPES)
def test_prototype_keeps_every_word_once(spec, page):
    chunker = strategies.chunker_from_spec(spec)
    chunks = chunker.chunk(page, "deep-headings.md")
    sections = chunker.sections(page)

    assert _words(c.text for c in chunks) == _words(body for _, _, body in sections)
    every_section = MarkdownChunker(max_depth=6).sections(page)
    assert set(_words(body for _, _, body in every_section)) <= set(
        _words(c.text for c in chunks)
    )


@pytest.mark.parametrize("spec", PROTOTYPES)
def test_prototype_never_crosses_a_section_unless_it_merges(spec, page):
    paths = {path for path, _, _ in MarkdownChunker(max_depth=6).sections(page)}

    for chunk in _chunks(spec, page):
        path = chunk.metadata["section_path"]
        info = chunk.metadata[strategies.CHUNKING_KEY]
        assert path in paths
        assert info["strategy"] == spec.split(":")[0]
        for member in info.get("merged_sections", [path]):
            assert (
                member == path
                or member.startswith(f"{path}/")
                or (member.rpartition("/")[0] == path.rpartition("/")[0])
            )


@pytest.mark.parametrize("spec", PROTOTYPES)
def test_prototype_cuts_between_sentences_and_keeps_code_whole(spec, page):
    chunks = _chunks(spec, page)
    titles = {title for _, title, _ in MarkdownChunker(max_depth=6).sections(page)}

    holding_code = [c for c in chunks if "value = 1" in c.text]
    assert len(holding_code) == 1
    code_line = next(line for line in page.splitlines() if line.startswith("# "))
    assert code_line in holding_code[0].text
    for chunk in chunks:
        last = chunk.text.split("\n\n")[-1].strip()
        assert last.endswith(".") or last.endswith("value = 1") or last in titles


def test_adaptive_merges_tiny_siblings_and_splits_the_long_section(page):
    chunks = _chunks("adaptive:budget=200,min_words=40", page)

    merged = [
        c.metadata[strategies.CHUNKING_KEY].get("merged_sections", []) for c in chunks
    ]
    tiny = next(m for m in merged if any("tiny-alpha" in path for path in m))
    assert sum("tiny-siblings/" in path for path in tiny) == 5
    long_parts = [
        c for c in chunks if c.metadata["section_path"] == "long-chapter/long-section"
    ]
    assert len(long_parts) > 1
    assert all(len(c.text.split()) <= 200 + 20 for c in long_parts)


def test_adaptive_merges_runs_of_tiny_sections_when_the_parent_does_not_fit(page):
    chunks = _chunks("adaptive:budget=50,min_words=20", page)

    merged = {
        tuple(c.metadata[strategies.CHUNKING_KEY]["merged_sections"])
        for c in chunks
        if "merged_sections" in c.metadata[strategies.CHUNKING_KEY]
    }
    tiny = [path for group in merged for path in group if "tiny-siblings/" in path]
    assert sorted(tiny) == sorted(
        f"long-chapter/tiny-siblings/tiny-{name}"
        for name in ("alpha", "bravo", "charlie", "delta", "echo")
    )
    assert all(len(group) > 1 for group in merged)


def test_paragraph_packs_up_to_the_budget(page):
    chunks = _chunks("paragraph:budget=150", page)

    assert all(len(c.text.split()) <= 150 for c in chunks)
    assert len(chunks) > len(MarkdownChunker(max_depth=5).chunk(page, "x"))


def test_breakpoint_respects_the_bounds(page):
    chunks = _chunks("breakpoint:budget=200,min_words=30", page)
    long_parts = [
        c for c in chunks if c.metadata["section_path"] == "long-chapter/long-section"
    ]

    assert len(long_parts) > 1
    assert all(30 <= len(c.text.split()) <= 200 for c in long_parts)


def test_parent_children_carry_their_section(page):
    chunker = strategies.chunker_from_spec("parent:child_words=80")
    chunks = chunker.chunk(page, "deep-headings.md")
    bodies = {path: body for path, _, body in chunker.sections(page)}

    for chunk in chunks:
        info = chunk.metadata[strategies.CHUNKING_KEY]
        assert info["parent_section"] == chunk.metadata["section_path"]
        assert info["parent_text"] == bodies[info["parent_section"]]
        assert chunk.text in info["parent_text"] or len(chunk.text.split()) <= 80


@pytest.mark.parametrize(
    "spec", ["baseline", "adaptive:budget=80", "paragraph:budget=60", "parent"]
)
def test_prototypes_attach_footnotes(spec):
    page = NOTES.read_text(encoding="utf-8")
    joined = f"{spec}{',' if ':' in spec else ':'}footnotes=attach"
    chunks = strategies.chunker_from_spec(joined).chunk(page, "footnotes.md")
    texts = [chunk.text for chunk in chunks]

    assert all("[^shared]: notealpha" not in t.split("Notes:")[0] for t in texts)
    calling = [t for t in texts if "Prima[^shared]" in t]
    assert calling and all("[^shared]: notealpha" in t for t in calling)


def test_parent_text_carries_the_notes_of_its_section():
    page = NOTES.read_text(encoding="utf-8")
    chunker = strategies.chunker_from_spec("parent:child_words=20,footnotes=attach")
    chunks = chunker.chunk(page, "footnotes.md")

    parents = {c.metadata[strategies.CHUNKING_KEY]["parent_text"] for c in chunks}
    calling = [text for text in parents if "Prima[^shared]" in text]
    assert calling and all("Notes:\n[^shared]: notealpha" in t for t in calling)


def test_bad_spec_is_refused():
    with pytest.raises(ValueError, match="strategy"):
        strategies.chunker_from_spec("fixed:budget=100")
    with pytest.raises(ValueError, match="headings"):
        strategies.chunker_from_spec("baseline:headings=inline")


# Headings


@pytest.mark.parametrize("spec", ["baseline", "paragraph:budget=150"])
def test_headings_none_is_the_body_only(spec, page):
    chunks = _chunks(
        f"{spec},headings=none" if ":" in spec else f"{spec}:headings=none", page
    )

    assert not any(c.text.startswith("#") for c in chunks)


def test_baseline_with_no_headings_is_todays_chunker(page):
    today = MarkdownChunker(max_depth=5).chunk(page, "x")
    baseline = strategies.chunker_from_spec("baseline").chunk(page, "x")

    assert [c.text for c in baseline] == [c.text for c in today]


@pytest.mark.parametrize("spec", ["baseline", "paragraph:budget=150"])
def test_headings_as_is_start_with_the_own_heading(spec, page):
    options = "headings=as-is"
    chunks = _chunks(f"{spec},{options}" if ":" in spec else f"{spec}:{options}", page)
    skipped = next(
        c for c in chunks if c.metadata["section_path"] == "introduction/skipped-level"
    )

    assert skipped.text.startswith("#### Skipped level\n\n")
    assert all(c.text.count("\n#") == 0 for c in chunks if "value = 1" not in c.text)


@pytest.mark.parametrize("spec", ["baseline", "paragraph:budget=150"])
def test_headings_prefixed_start_with_every_containing_heading(spec, page):
    options = "headings=prefixed"
    chunks = _chunks(f"{spec},{options}" if ":" in spec else f"{spec}:{options}", page)
    by_path: dict[str, list] = {}
    for chunk in chunks:
        by_path.setdefault(chunk.metadata["section_path"], []).append(chunk)

    skipped = by_path["introduction/skipped-level"][0]
    assert skipped.text.startswith(
        "# Deep headings\n## Introduction\n#### Skipped level\n\n"
    )
    long_parts = by_path["long-chapter/long-section"]
    assert len(long_parts) > 1
    assert all(
        c.text.startswith("# Deep headings\n## Long chapter\n### Long section\n\n")
        for c in long_parts
    )


def test_headings_prefixed_use_the_h1_when_the_page_has_one():
    text = "# Book\n\n## Part\n\nAlpha beta gamma.\n"
    chunks = strategies.chunker_from_spec("baseline:headings=prefixed").chunk(text, "b")

    assert chunks[-1].text == "# Book\n## Part\n\nAlpha beta gamma."


# Runner


def test_runner_swaps_the_markdown_chunker_and_restores_it(tmp_path):
    shutil.copy(DEEP, tmp_path / DEEP.name)
    spec = "paragraph:budget=150,headings=prefixed"

    with strategies.use_strategy(spec):
        inside = chunk_folder(tmp_path, "composite:max_depth=4")
    after = chunk_folder(tmp_path)

    assert {c.metadata[strategies.CHUNKING_KEY]["strategy"] for c in inside} == {
        "paragraph"
    }
    assert all(c.text.startswith("# Deep headings") for c in inside)
    assert not any(strategies.CHUNKING_KEY in c.metadata for c in after)
    assert type(resolve_chunker("markdown")) is MarkdownChunker


def test_runner_restores_the_chunker_after_an_error():
    with pytest.raises(RuntimeError):
        with strategies.use_strategy("paragraph"):
            raise RuntimeError("boom")

    assert type(resolve_chunker("markdown")) is MarkdownChunker


def test_runner_restores_the_options_of_the_chunker():
    with strategies.use_strategy("paragraph"):
        pass

    composite = resolve_chunker("composite:max_depth=5")
    members = {type(member): member for member in composite._chunkers}
    assert members[MarkdownChunker]._max_depth == 5


def test_runner_gives_the_manifest_depth_to_the_strategy():
    with strategies.use_strategy("paragraph"):
        composite = resolve_chunker("composite:max_depth=2")

    depths = [
        member._max_depth
        for member in composite._chunkers
        if isinstance(member, strategies.StrategyChunker)
    ]
    assert depths == [2]


@pytest.mark.parametrize(
    ("section", "expected"),
    [("  max_depth: 2\n", 2), ("  max_depth: 3\n", 3), ("", 5)],
)
def test_runner_cuts_at_the_depth_a_manifest_sets(tmp_path, section, expected):
    from duckdb_vectors.manifest import load_manifest

    manifest = tmp_path / "m.yaml"
    manifest.write_text(f"version: 1\nchunking:\n  strategy: paragraph\n{section}")
    with strategies.benchmark_manifests():
        chunking = load_manifest(manifest).chunking
    with strategies.use_strategy("paragraph"):
        composite = resolve_chunker(chunking.spec())

    depths = [
        member._max_depth
        for member in composite._chunkers
        if isinstance(member, strategies.StrategyChunker)
    ]
    assert depths == [expected]


def test_runner_passes_manifest_options_under_the_spec():
    chunker = strategies.chunker_from_spec(
        "paragraph:budget=99", "max_depth=4,footnotes=keep"
    )

    assert chunker._max_depth == 4
    assert chunker._budget == 99


def test_describe_reports_chunks_of_a_folder(tmp_path):
    shutil.copy(DEEP, tmp_path / DEEP.name)

    report = strategies.describe("paragraph:budget=150", tmp_path)

    assert report["chunks"] > 10
    assert report["max"] <= 150


def test_run_calls_a_command_with_the_strategy_in_place(capsys):
    code = strategies.main(["--chunking", "strategy=paragraph", "--", "--help"])

    assert code == 0
    assert "duckdb-vectors" in capsys.readouterr().out
    assert type(resolve_chunker("markdown")) is MarkdownChunker


def test_profile_follows_commonmark_for_heading_lines():
    text = "## Real\n\nword\n\n" + "#" * 47 + "\n\n#hashtag word\n"
    result = profile.profile_text(text)

    assert [s.title for s in result.sections] == ["Real"]
    assert result.sections[0].own_words == 4


# LLM-driven strategy


class RecordingEngine:
    """Answers with fixed starts and records the prompts it is given."""

    usage = None

    def __init__(self, answer: str = '{"starts": [0, 3]}') -> None:
        self.answer = answer
        self.prompts: list[str] = []

    def invoke(self, system: str, blocks: list[dict], max_tokens: int) -> str:
        self.prompts.append(blocks[0]["text"])
        return self.answer


def _llm(spec: str, engine, cache: Path):
    from duckdb_vectors.generation.model import Model

    chunker = strategies.chunker_from_spec(f"{spec},cache={cache}")
    chunker._model = Model("fake", engine=engine)
    return chunker


def test_llm_cuts_where_the_model_says(page, tmp_path):
    engine = RecordingEngine('{"starts": [0, 4, 9]}')
    chunker = _llm("llm:budget=200,min_words=10", engine, tmp_path)

    chunks = chunker.chunk(page, "deep-headings.md")

    long_parts = [
        c for c in chunks if c.metadata["section_path"] == "long-chapter/long-section"
    ]
    assert len(engine.prompts) == 1
    assert "<units>" in engine.prompts[0] and "[4] " in engine.prompts[0]
    assert len(long_parts) >= 3
    assert all(len(c.text.split()) <= 200 for c in long_parts)
    assert _words(c.text for c in chunks) == _words(
        body for _, _, body in chunker.sections(page)
    )


def test_llm_answers_are_cached_on_disk(page, tmp_path):
    first = RecordingEngine('{"starts": [0, 4, 9]}')
    before = _llm("llm:budget=200,min_words=10", first, tmp_path).chunk(page, "x.md")
    second = RecordingEngine("not json")
    after = _llm("llm:budget=200,min_words=10", second, tmp_path).chunk(page, "x.md")

    assert second.prompts == []
    assert [c.text for c in after] == [c.text for c in before]


def test_llm_asks_only_for_listed_pages_and_falls_back_on_bad_answers(page, tmp_path):
    engine = RecordingEngine("no boundaries here")
    spec = "llm:budget=200,min_words=10,pages=other.md|deep-headings.md"
    chunker = _llm(spec, engine, tmp_path)

    skipped = chunker.chunk(page, "pages/elsewhere.md")
    assert engine.prompts == []
    fallback = chunker.chunk(page, "pages/deep-headings.md")
    assert len(engine.prompts) == 1
    paragraph = strategies.chunker_from_spec("paragraph:budget=200")
    expected = [c.text for c in paragraph.chunk(page, "x.md")]
    assert [c.text for c in skipped] == expected
    assert [c.text for c in fallback] == expected


def test_llm_runs_offline_with_the_stub_model(page, tmp_path):
    chunker = strategies.chunker_from_spec(f"llm:budget=200,cache={tmp_path}")

    chunks = chunker.chunk(page, "deep-headings.md")

    assert {c.metadata[strategies.CHUNKING_KEY]["strategy"] for c in chunks} == {"llm"}
    assert all(len(c.text.split()) <= 200 for c in chunks)
    assert list(tmp_path.glob("*.json"))


# Scoring strategy E


def test_parent_keys_map_children_to_their_section(page):
    chunks = _chunks("parent:child_words=80", page)
    keys = strategies.parent_keys(chunks)

    long_parts = [
        c.chunk_id
        for c in chunks
        if c.metadata["section_path"] == "long-chapter/long-section"
    ]
    assert len(long_parts) > 1
    assert {keys[chunk_id] for chunk_id in long_parts} == {
        "deep-headings.md#long-chapter/long-section"
    }


def test_parent_item_and_store_rank_parents_once():
    from duckdb_vectors.evaluation.validation import Item
    from duckdb_vectors.models import Chunk, SearchResult

    keys = {"a1": "p#a", "a2": "p#a", "b1": "p#b", "c1": "p#c"}
    item = Item(
        id="q",
        text="q",
        stratum="local",
        golden=["a1", "a2"],
        alternatives=[["b1", "a2"]],
        grades={"a1": 1, "a2": 2, "c1": 0},
    )

    mapped = strategies.parent_item(item, keys)
    assert mapped.golden == ["p#a"]
    assert mapped.alternatives == [["p#b", "p#a"]]
    assert mapped.grades == {"p#a": 2, "p#c": 0}

    class Store:
        def query(self, text, top_k=None, hybrid=True):
            ids = ["a1", "a2", "b1", "a1", "c1"][:top_k]
            return [
                SearchResult(chunk=Chunk(chunk_id=i, text=i), score=1.0) for i in ids
            ]

    hits = strategies.ParentStore(Store(), keys).query("q", top_k=2)
    assert [hit.chunk.chunk_id for hit in hits] == ["p#a", "p#b"]


def test_parent_strategy_scores_parents_in_evaluate_retrieval(tmp_path):
    from duckdb_vectors.evaluation import evaluate as ev
    from duckdb_vectors.evaluation.validation import Item

    pages = tmp_path / "pages"
    pages.mkdir()
    shutil.copy(DEEP, pages / DEEP.name)
    spec = "parent:child_words=80"
    with strategies.use_strategy(spec):
        chunks = chunk_folder(pages)
        golden = next(
            c for c in chunks if c.metadata["section_path"].endswith("long-section")
        )
        item = Item(id="q", text=golden.text, stratum="local", golden=[golden.chunk_id])
        report = ev.run_evaluation(pages, [item], "hashing", ev.Scenario(), ks=(5,))
    restored = ev.run_evaluation(pages, [item], "hashing", ev.Scenario(), ks=(5,))

    assert report["conditions"]["baseline"]["vector"]["k"]["5"]["pass"] == 1.0
    assert report["parents"] < report["chunks"]
    assert "parents" not in restored
    assert ev.evaluate is strategies._EVALUATE


# Manifests


def test_runner_reads_the_strategy_from_the_chunking_section(tmp_path):
    manifest = tmp_path / "m.yaml"
    manifest.write_text(
        "version: 1\nchunking:\n  strategy: llm\n  budget: 99\n  max_depth: 5\n"
        "  pages: [a.md, b.md]\n"
    )
    plain = tmp_path / "plain.yaml"
    plain.write_text("version: 1\nchunking:\n  max_depth: 5\n")

    assert strategies.manifest_strategy(["pool-passages", "--manifest", str(manifest)])
    assert (
        strategies.manifest_strategy(["x", f"--manifest={manifest}"])
        == "llm:budget=99,pages=a.md|b.md"
    )
    assert strategies.manifest_strategy(["--manifest", str(plain)]) is None
    assert strategies.manifest_strategy(["--help"]) is None


def test_chunking_option_takes_the_keys_of_the_manifest():
    assert (
        strategies.spec_from_keys("strategy=paragraph,budget=300,headings=prefixed")
        == "paragraph:budget=300,headings=prefixed"
    )
    assert strategies.spec_from_keys("budget=300") == "baseline:budget=300"


def test_benchmark_keys_pass_validation_only_inside_the_runner(tmp_path):
    from duckdb_vectors.manifest import ManifestError, load_manifest

    manifest = tmp_path / "m.yaml"
    manifest.write_text(
        "version: 1\nchunking:\n  strategy: paragraph\n  budget: 300\n"
        "  headings: prefixed\n  max_depth: 5\n"
    )

    with strategies.benchmark_manifests():
        loaded = load_manifest(manifest)
    assert loaded.chunking.max_depth == 5
    with pytest.raises(ManifestError, match="strategy"):
        load_manifest(manifest)


def test_make_manifests_writes_one_per_strategy_and_heading(tmp_path):
    from scripts import make_chunking_manifests as manifests

    written = manifests.write_manifests(tmp_path, work_root=tmp_path / "work")

    names = {path.stem for path in written}
    assert names == {
        f"{strategy}-{headings}"
        for strategy in ("baseline", "adaptive", "paragraph", "parent")
        for headings in ("none", "prefixed")
    }
    text = (tmp_path / "adaptive-prefixed.yaml").read_text()
    spec = strategies.manifest_strategy(
        ["--manifest", str(tmp_path / "adaptive-prefixed.yaml")]
    )
    assert spec == "adaptive:budget=400,min_words=80,headings=prefixed"
    assert "  strategy: adaptive\n" in text
    assert "footnotes" not in text
    assert "potion-multilingual-128M" in text
    assert f"work: {tmp_path / 'work' / 'chunking-adaptive-prefixed'}" in text


# Cost savings


def _questions(splits: list[str]):
    from duckdb_vectors.evaluation.validation import Item, ValidationSet

    return ValidationSet(
        corpus="deep",
        items=[
            Item(id=f"q{n}", text="Lorem ipsum dolor", stratum="local", split=split)
            for n, split in enumerate(splits)
        ],
    )


def test_pool_split_pools_only_the_questions_of_one_split(page):
    from duckdb_vectors.evaluation import validation as v

    original = v.pool
    validation = _questions(["dev", "test", "dev"])
    chunks = MarkdownChunker(max_depth=5).chunk(page, "deep-headings.md")
    for chunk in chunks:
        chunk.locator = f"file://{chunk.locator}"

    with strategies.pool_split("dev"):
        report = v.pool(validation, chunks, ["hashing"], depth=5)

    assert [item.id for item in validation.items] == ["q0", "q1", "q2"]
    assert [bool(item.pooled) for item in validation.items] == [True, False, True]
    assert report["split"] == "dev"
    assert v.pool is original


def _manifest(folder: Path, name: str, spec: str) -> Path:
    strategy, _, options = spec.partition(":")
    keys = "".join(
        f"  {key}: {value}\n"
        for key, value in strategies.parse_options(options).items()
    )
    path = folder / f"{name}.yaml"
    path.write_text(
        f"version: 1\npages: pages\nwork: work-{name}\n"
        "embeddings:\n  model: hashing\nchunking:\n  max_depth: 5\n"
        f"  strategy: {strategy}\n{keys}",
        encoding="utf-8",
    )
    return path


@pytest.fixture
def twins(tmp_path):
    from duckdb_vectors.evaluation import validation as v

    (tmp_path / "pages").mkdir()
    shutil.copy(DEEP, tmp_path / "pages" / DEEP.name)
    source = _manifest(tmp_path, "none", "paragraph:budget=150")
    target = _manifest(tmp_path, "prefixed", "paragraph:budget=150,headings=prefixed")
    validation = _questions(["dev"])
    validation.items[0].golden = ["deep-headings.md:3"]
    validation.items[0].grades = {"deep-headings.md:3": 2}
    v.save_set(tmp_path / "work-none", validation)
    return tmp_path, source, target


def test_reuse_grades_copies_the_judged_questions_to_the_twin(twins):
    from duckdb_vectors.evaluation import validation as v

    folder, source, target = twins

    report = strategies.reuse_grades(source, target)

    copied = v.load_set(folder / "work-prefixed")
    assert copied.items[0].golden == ["deep-headings.md:3"]
    assert copied.items[0].grades == {"deep-headings.md:3": 2}
    assert copied.steps[-1]["step"] == "reuse-grades"
    assert report["chunks"] > 10


def test_same_body_sets_aside_only_the_heading_lines():
    code = "# comment of a listing\n\nvalue = 1"

    assert strategies.same_body(code, f"# Book\n## Part\n\n{code}")
    assert strategies.same_body(code, code)
    assert not strategies.same_body(code, "# Book\n\nvalue = 1")
    assert not strategies.same_body(code, f"Intro\n\n{code}")
    assert not strategies.same_body(None, code)


def test_reuse_grades_refuses_chunks_that_differ_beyond_headings(twins):
    folder, source, _ = twins
    other = _manifest(folder, "adaptive", "adaptive:budget=150,headings=prefixed")

    with pytest.raises(ValueError, match="differ"):
        strategies.reuse_grades(source, other)
    assert not (folder / "work-adaptive" / "validation.json").exists()


def test_reuse_grades_keeps_judged_questions_of_the_target(twins):
    from duckdb_vectors.evaluation import validation as v

    folder, source, target = twins
    v.save_set(folder / "work-prefixed", _questions(["dev"]))

    with pytest.raises(ValueError, match="already"):
        strategies.reuse_grades(source, target)


def test_reuse_grades_refreshes_a_copy_it_made(twins):
    from duckdb_vectors.evaluation import validation as v

    folder, source, target = twins
    strategies.reuse_grades(source, target)
    judged = v.load_set(folder / "work-none")
    judged.items[0].grades["deep-headings.md:4"] = 1
    v.save_set(folder / "work-none", judged)

    strategies.reuse_grades(source, target)

    copied = v.load_set(folder / "work-prefixed")
    assert copied.items[0].grades["deep-headings.md:4"] == 1


def test_runner_reuses_grades_before_any_command(twins, capsys):
    folder, source, target = twins

    code = strategies.main(["--reuse-grades", str(source), str(target)])

    assert code == 0
    assert (folder / "work-prefixed" / "validation.json").exists()
    assert "reuse-grades" in capsys.readouterr().out


def test_make_manifests_adds_the_batch_section_when_asked(tmp_path):
    from duckdb_vectors.manifest import load_manifest
    from scripts import make_chunking_manifests as manifests

    plain = manifests.write_manifests(tmp_path / "plain", work_root=tmp_path)
    batch = manifests.write_manifests(
        tmp_path / "batch",
        work_root=tmp_path,
        batch_bucket="a-bucket",
        batch_role_arn="arn:aws:iam::000000000000:role/a-role",
    )

    with strategies.benchmark_manifests():
        assert load_manifest(plain[0]).batch is None
        loaded = load_manifest(batch[0])
    assert loaded.batch.bedrock_bucket == "a-bucket"
    assert loaded.batch.bedrock_role_arn.endswith("role/a-role")
    with pytest.raises(ValueError, match="both"):
        manifests.write_manifests(tmp_path / "x", batch_bucket="a-bucket")


# Scoring at an equal word budget


def _hit(chunk_id: str, words: int):
    from duckdb_vectors.models import Chunk, SearchResult

    return SearchResult(chunk=Chunk(chunk_id=chunk_id, text="w " * words), score=1.0)


def test_budget_store_returns_whole_passages_within_the_budget():
    class Store:
        def query(self, text, top_k=None, hybrid=True):
            return [_hit("a", 200), _hit("b", 300), _hit("c", 100)][:top_k]

    def ids(budget: int) -> list[str]:
        hits = strategies.BudgetStore(Store(), budget).query("q", top_k=1)
        return [hit.chunk.chunk_id for hit in hits]

    assert ids(150) == []
    assert ids(200) == ["a"]
    assert ids(499) == ["a"]
    assert ids(600) == ["a", "b", "c"]


@pytest.mark.parametrize("spec", ["paragraph:budget=150", "parent:child_words=80"])
def test_word_budget_scoring_reads_k_as_words(spec, tmp_path):
    from duckdb_vectors.evaluation import evaluate as ev
    from duckdb_vectors.evaluation.validation import Item

    pages = tmp_path / "pages"
    pages.mkdir()
    shutil.copy(DEEP, pages / DEEP.name)
    with strategies.use_strategy(spec):
        chunks = chunk_folder(pages)
    golden = next(
        c for c in chunks if c.metadata["section_path"].endswith("long-section")
    )
    item = Item(id="q", text=golden.text, stratum="local", golden=[golden.chunk_id])

    with strategies.word_budget_scoring(), strategies.use_strategy(spec):
        report = ev.run_evaluation(
            pages, [item], "hashing", ev.Scenario(), ks=(10, 5000)
        )

    scores = report["conditions"]["baseline"]["vector"]["k"]
    assert set(scores) == {"10", "5000"}
    assert scores["10"]["pass"] == 0.0
    assert scores["5000"]["pass"] == 1.0
    assert report["k_unit"] == "words"
    assert ev.evaluate is strategies._EVALUATE
    assert ev.run_evaluation is strategies._RUN_EVALUATION


def test_parent_store_charges_the_words_of_the_parent():
    class Store:
        def query(self, text, top_k=None, hybrid=True):
            return [_hit("a1", 50), _hit("a2", 50)]

    keys = {"a1": "p#a", "a2": "p#a"}
    parents = strategies.ParentStore(Store(), keys, {"p#a": "w " * 700})
    hits = strategies.BudgetStore(parents, 600).query("q", top_k=5)

    assert hits == []
    assert len(strategies.BudgetStore(parents, 700).query("q", top_k=5)) == 1
