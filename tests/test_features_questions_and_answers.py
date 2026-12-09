"""Steps of the questions-and-answers scenarios in ``features/`` (issue #117).

Each scenario works on a copy of ``fixtures/tagged`` under ``tmp_path``, with
the ``hashing`` embedder. Commands run in-process through Typer's runner, and
the conversion script through its ``main``.
"""

import contextlib
import io
import json
import shlex
import shutil
from pathlib import Path

import pytest
import yaml
from pytest_bdd import given, parsers, scenarios, then, when
from typer.testing import CliRunner

from duckdb_vectors.cli import app
from duckdb_vectors.evaluation.quotes import resolve
from duckdb_vectors.evaluation.reference import ReferenceSet, load_reference_set
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.models import Chunk
from duckdb_vectors.store import VectorStore
from scripts import convert_questions_and_answers as conversion

ROOT = Path(__file__).resolve().parent.parent
FEATURES = ROOT / "features"
REFERENCE = ROOT / "fixtures" / "evaluation" / "tagged" / "reference-set.yaml"
FILE = ".questions-and-answers.yaml"
OFFLINE = "version: 1\nembeddings: local:hashing\n"
QUOTE = "The refund window is 30 days from the invoice date."
QUESTION = "contextual-39939ca7e4"  # quotes refund-policy.md
DATA_RETENTION = "local-afd5aef551"  # quotes data-retention.md
runner = CliRunner()

scenarios(
    str(FEATURES / "one-file-scores-any-chunking.feature"),
    str(FEATURES / "existing-judged-questions-become-quotes.feature"),
    str(FEATURES / "edited-pages-show-up-as-stale-questions.feature"),
)


class Outcome:
    def __init__(self, status: int, output: str) -> None:
        self.status = status
        self.output = output


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    return {"tmp": tmp_path}


def _kb(world: dict) -> Path:
    return world["kb"]


def _manifest(world: dict) -> Path:
    return _kb(world) / ".duckdb-vectors.yaml"


def _scenarios(world: dict) -> Path:
    folder = world["tmp"] / "scenarios"
    if not folder.exists():
        folder.mkdir()
        shutil.copy(ROOT / "fixtures" / "scenarios" / "title.yaml", folder)
    return folder


def _expand(world: dict, text: str) -> str:
    # POSIX paths: shlex.split drops the backslashes of Windows paths (#111)
    return text.format(
        kb=_kb(world).as_posix(),
        reference=REFERENCE.as_posix(),
        manifest=_manifest(world).as_posix(),
        scenarios=_scenarios(world).as_posix(),
    )


def _latest(folder: Path, pattern: str) -> dict:
    paths = sorted(folder.glob(pattern), key=lambda path: path.stat().st_mtime)
    assert paths, f"nothing matches {pattern} in {folder}"
    return json.loads(paths[-1].read_text(encoding="utf-8"))


def _result(world: dict) -> dict:
    return world.get("result") or _latest(
        _kb(world) / ".duckdb-vectors" / "results", "*.json"
    )


def _campaign(world: dict) -> dict:
    return _latest(_kb(world) / ".duckdb-vectors" / "results", "*/campaign.json")


def _edit(world: dict, page: str, old: str, new: str) -> None:
    path = _kb(world) / page
    path.write_text(
        path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8"
    )


# Copies and edits


@given(parsers.re(r'a copy of "(?P<fixture>[^"]+)" with its questions and answers$'))
def a_copy_with_questions(world: dict, fixture: str) -> None:
    kb = world["tmp"] / "kb"
    shutil.copytree(ROOT / fixture, kb)
    assert (kb / FILE).is_file()
    _manifest_of(world, kb)


@given(parsers.re(r'a copy of "(?P<fixture>[^"]+)"$'))
def a_copy(world: dict, fixture: str) -> None:
    kb = world["tmp"] / "kb"
    shutil.copytree(ROOT / fixture, kb)
    (kb / FILE).unlink(missing_ok=True)
    _manifest_of(world, kb)


def _manifest_of(world: dict, kb: Path) -> None:
    (kb / ".duckdb-vectors.yaml").write_text(OFFLINE, encoding="utf-8")
    world["kb"] = kb
    world["before"] = {FILE: (kb / FILE).read_bytes()} if (kb / FILE).exists() else {}


@given("the work folder is empty")
def no_work_folder(world: dict) -> None:
    assert not (_kb(world) / ".duckdb-vectors").exists()


@given("a sentence quoted by a question is edited in its page")
@when("a sentence quoted by a question is edited in its page")
def edit_a_quote(world: dict) -> None:
    _edit(world, "refund-policy.md", "30 days", "31 days")
    world["question"] = QUESTION


@given("the page quoted by a question is removed")
def remove_a_page(world: dict) -> None:
    (_kb(world) / "refund-policy.md").unlink()
    world["question"] = QUESTION


@given("every page quoted by a dev question is removed")
def remove_dev_pages(world: dict) -> None:
    for name in ("incident-response.md", "onboarding.md", "pricing.md"):
        (_kb(world) / name).unlink()


@given("a chunking whose boundary cuts through a quote")
def a_quote_across_a_boundary(world: dict) -> None:
    """The quote runs from the end of one section into the next one: it is in
    the page, but no chunk of the section chunker holds it or lies inside it."""
    path = _kb(world) / FILE
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    for question in data["questions"]:
        if question["id"] == DATA_RETENTION:
            question["evidence"][0]["quote"] = (
                "is closed.\n\n## Details\n\nBackups age out"
            )
    path.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    world["question"] = DATA_RETENTION


# Commands


@when(parsers.re(r'duckdb-vectors runs "(?P<args>[^"]+)"$'))
def run_command(world: dict, args: str) -> None:
    result = runner.invoke(
        app,
        ["--manifest", str(_manifest(world)), *shlex.split(_expand(world, args))],
    )
    world["outcome"] = Outcome(result.exit_code, result.output)
    world.pop("result", None)


@when(parsers.re(r'the conversion script runs "(?P<args>[^"]+)"$'))
def run_script(world: dict, args: str) -> None:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = conversion.main(shlex.split(_expand(world, args)))
    world["outcome"] = Outcome(status, out.getvalue() + err.getvalue())
    if status == 0:
        world["summary"] = json.loads(out.getvalue())


@when("evaluate-retrieval runs under two manifests with different chunkings")
def two_chunkings(world: dict) -> None:
    world["results"] = []
    for index, depth in enumerate((3, 1)):
        manifest = _kb(world) / f"depth-{depth}.yaml"
        manifest.write_text(
            OFFLINE + f"chunking:\n  max_depth: {depth}\n", encoding="utf-8"
        )
        target = world["tmp"] / f"result-{index}.json"
        result = runner.invoke(
            app,
            [
                "--manifest",
                str(manifest),
                "evaluate-retrieval",
                "--split",
                "all",
                "--top-k",
                "5",
                "--results",
                str(target),
            ],
        )
        assert result.exit_code == 0, result.output
        world["results"].append(json.loads(target.read_text(encoding="utf-8")))


@when(parsers.re(r'the folder "(?P<folder>[^"]+)" is indexed$'))
def index(world: dict, folder: str) -> None:
    store = VectorStore(db_path=str(world["tmp"] / "kb.duckdb"), backend="hashing")
    try:
        index_folder(store, Path(_expand(world, folder)), recursive=True)
        world["sources"] = [chunk.source for chunk in store.list_vectors()]
    finally:
        store.close()


@then(parsers.re(r"it exits with status (?P<status>\d+)$"))
def exits_with(world: dict, status: str) -> None:
    outcome = world["outcome"]
    assert outcome.status == int(status), outcome.output


@then("it exits with an error")
def exits_with_an_error(world: dict) -> None:
    assert world["outcome"].status != 0, world["outcome"].output


@then(parsers.re(r'the output says "(?P<text>[^"]+)"$'))
def output_says(world: dict, text: str) -> None:
    assert text in world["outcome"].output, world["outcome"].output


@then(parsers.re(r'the file "(?P<name>[^"]+)" is unchanged$'))
def unchanged(world: dict, name: str) -> None:
    assert (_kb(world) / name).read_bytes() == world["before"][name]


# Results of a run


@then(parsers.re(r'the result scores the dev questions of "(?P<name>[^"]+)"$'))
def scores_dev(world: dict, name: str) -> None:
    reference = load_reference_set(_kb(world) / name)
    dev = {q.id for q in reference.questions if q.split == "dev" and q.valid}
    assert set(_result(world)["items"]) == dev


@then(parsers.re(r'the result names the file "(?P<name>[^"]+)"$'))
def names_the_file(world: dict, name: str) -> None:
    assert _result(world)["questions_from"]["path"].endswith(name)


@then("the result names a file of version 1")
def names_version_1(world: dict) -> None:
    assert _result(world)["questions_from"]["version"] == 1


@then("both results carry the same file digest")
def same_digest(world: dict) -> None:
    first, second = world["results"]
    assert first["questions_from"]["digest"] == second["questions_from"]["digest"]


@then(
    "both results list the same question ids, "
    "apart from the unreachable ones each reports"
)
def same_ids(world: dict) -> None:
    first, second = (
        set(r["items"]) | set(r["excluded"]["unreachable"]) for r in world["results"]
    )
    assert first == second


@then(parsers.re(r'the campaign records the digest of "(?P<name>[^"]+)"$'))
def campaign_digest(world: dict, name: str) -> None:
    expected = load_reference_set(_kb(world) / name).digest()
    assert _campaign(world)["questions_from"]["digest"] == expected


@then("the campaign records the digest of the given reference set")
def campaign_given(world: dict) -> None:
    expected = load_reference_set(REFERENCE).digest()
    assert _campaign(world)["questions_from"]["digest"] == expected


@then(parsers.re(r'no chunk comes from "(?P<name>[^"]+)"$'))
def not_indexed(world: dict, name: str) -> None:
    assert world["sources"]
    assert not any(source.endswith(name) for source in world["sources"])


# Matching one chunk


def _one_question(quote: str, grade: int) -> ReferenceSet:
    return ReferenceSet.model_validate(
        {
            "version": 2,
            "corpus": "unit",
            "licence": "CC0-1.0",
            "questions": [
                {
                    "id": "q1",
                    "question": "How long?",
                    "answer": "Thirty days.",
                    "stratum": "local",
                    "split": "test",
                    "valid": True,
                    "evidence": [
                        {"page": "refund-policy.md", "quote": quote, "grade": grade}
                    ],
                }
            ],
        }
    )


@given(parsers.re(r"a quote graded (?P<grade>\d) on a page$"))
def a_quote(world: dict, grade: str) -> None:
    world["reference"] = _one_question(QUOTE, int(grade))


@given(parsers.re(r"a retrieved chunk of that page that (?P<relation>.+)$"))
def a_chunk(world: dict, relation: str) -> None:
    texts = {
        "contains the quote in other case and spacing": "Summary.  "
        + QUOTE.upper().replace(" ", "\n"),
        "is shorter than the quote and lies wholly inside it": "refund window is 30",
        "overlaps the quote only in part": "from the invoice date. Ask support.",
        "carries the quote only in its projected tags": "Ask support.",
        "carries the quote only in its projected context": "Ask support.",
    }
    metadata = {"tags": QUOTE} if "projected" in relation else {}
    world["chunk"] = Chunk(
        chunk_id="refund-policy.md:0",
        source="refund-policy.md",
        text=texts[relation],
        metadata=metadata,
    )


@when("the chunk is scored")
def score_the_chunk(world: dict) -> None:
    items, _ = resolve(world["reference"], [world["chunk"]])
    world["grades"] = items[0].grades if items else {}


@then(parsers.re(r"it counts with grade (?P<grade>\d)$"))
def counts(world: dict, grade: str) -> None:
    assert world["grades"] == {"refund-policy.md:0": int(grade)}


@then("it does not count")
def does_not_count(world: dict) -> None:
    assert world["grades"] == {}


# Conversion


@then(
    parsers.re(
        r'"(?P<name>[^"]+)" holds every valid question with its answer, '
        r"stratum, source, split and validity$"
    )
)
def holds_every_question(world: dict, name: str) -> None:
    written = load_reference_set(_kb(world) / name)
    source = load_reference_set(REFERENCE)
    fields = ("question", "answer", "stratum", "source", "split", "valid")
    assert [[getattr(q, f) for f in fields] for q in written.questions] == [
        [getattr(q, f) for f in fields] for q in source.questions
    ]


@then(parsers.re(r'"(?P<name>[^"]+)" holds one quote per golden passage$'))
def one_quote_per_golden(world: dict, name: str) -> None:
    written = {q.id: q for q in load_reference_set(_kb(world) / name).questions}
    for question in load_reference_set(REFERENCE).questions:
        assert len(written[question.id].golden_quotes) == len(question.golden)


@then(
    parsers.re(
        r'the files "(?P<first>[^"]+)" and "(?P<second>[^"]+)" '
        r"have the same questions and quotes$"
    )
)
def same_questions(world: dict, first: str, second: str) -> None:
    a, b = (load_reference_set(_kb(world) / name) for name in (first, second))
    assert a.digest() == b.digest()


@then(
    parsers.re(r'the files "(?P<first>[^"]+)" and "(?P<second>[^"]+)" are identical$')
)
def identical(world: dict, first: str, second: str) -> None:
    kb = _kb(world)
    assert (kb / first).read_bytes() == (kb / second).read_bytes()


CHUNK = (
    "Plans renew yearly. The refund window is 30 days. "
    "It starts from the invoice date. Support answers questions."
)


@given("a graded chunk and a reference answer")
def a_graded_chunk(world: dict) -> None:
    world["chunk_text"] = CHUNK
    world["answer"] = "30 days from the invoice date"


@given("a graded chunk with no sentence sharing a word with the answer")
def a_chunk_without_the_answer(world: dict) -> None:
    world["chunk_text"] = CHUNK
    world["answer"] = "nothing in common"


@when("the chunk becomes a quote")
def becomes_a_quote(world: dict) -> None:
    page = "# Refunds\n\n" + world["chunk_text"]
    world["quote"], world["fallback"] = conversion.best_quote(
        world["chunk_text"], world["answer"], page
    )


@then(
    "the quote is the run of at most two consecutive sentences that shares the "
    "most words with the answer"
)
def best_run(world: dict) -> None:
    assert world["quote"] == (
        "The refund window is 30 days. It starts from the invoice date."
    )


@then("the quote is taken from the page text, not from projected tags or context")
def from_the_page(world: dict) -> None:
    assert world["quote"] in world["chunk_text"]


@then("the quote is the first sentences of the chunk")
def first_sentences(world: dict) -> None:
    assert world["quote"] == "Plans renew yearly. The refund window is 30 days."


@then("the conversion summary lists the quote for review")
def listed_for_review(world: dict) -> None:
    assert world["fallback"]


# Stale and unreachable questions


@then("no question is excluded as stale")
def none_stale(world: dict) -> None:
    assert _result(world)["excluded"]["stale"] == []


@then("the result lists that question as stale, with the missing quote")
def stale_with_quote(world: dict) -> None:
    assert _result(world)["excluded"]["stale"] == [world["question"]]
    outcome = runner.invoke(
        app, ["--manifest", str(_manifest(world)), "check-questions-and-answers"]
    )
    assert QUOTE in outcome.output


@then("the result lists that question as stale")
def stale(world: dict) -> None:
    assert world["question"] in _result(world)["excluded"]["stale"]


@then(
    parsers.re(
        r"the result records (?P<count>\d+) (?P<kind>stale|unreachable) question$"
    )
)
def records(world: dict, count: str, kind: str) -> None:
    assert len(_result(world)["excluded"][kind]) == int(count)


@then("that question is not scored")
def not_scored(world: dict) -> None:
    assert world["question"] not in _result(world)["items"]


@then("the output names that question")
def output_names(world: dict) -> None:
    assert world["question"] in world["outcome"].output


@then("nothing was indexed")
def nothing_indexed(world: dict) -> None:
    assert not (_kb(world) / "chunks.duckdb").exists()


@then("the result lists that question as unreachable, with the quote")
def unreachable(world: dict) -> None:
    assert _result(world)["excluded"]["unreachable"] == [world["question"]]
