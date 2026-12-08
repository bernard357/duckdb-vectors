"""convert_questions_and_answers: chunk ids become quotes, once per store (#117)."""

import json
import shutil
from pathlib import Path

import pytest

from duckdb_vectors.evaluation.reference import load_reference_set, to_validation
from duckdb_vectors.evaluation.validation import save_set
from scripts.convert_questions_and_answers import best_quote, main, sentences

ROOT = Path(__file__).resolve().parent.parent
TAGGED = ROOT / "fixtures" / "tagged"
REFERENCE = ROOT / "fixtures" / "evaluation" / "tagged" / "reference-set.yaml"
FILE = ".questions-and-answers.yaml"


@pytest.fixture
def pages(tmp_path):
    folder = tmp_path / "tagged"
    shutil.copytree(TAGGED, folder)
    (folder / FILE).unlink()
    (folder / ".duckdb-vectors.yaml").write_text(
        "version: 1\nembeddings: local:hashing\n"
    )
    return folder


def convert(pages, *args):
    return main(["--manifest", str(pages / ".duckdb-vectors.yaml"), *args])


def test_sentences_end_at_marks_and_line_breaks():
    text = "First one. Second one!\n## A heading\nThird… and more? Last"
    assert [text[a:b] for a, b in sentences(text)] == [
        "First one.",
        "Second one!",
        "## A heading",
        "Third…",
        "and more?",
        "Last",
    ]


def test_the_best_run_shares_the_most_words_with_the_answer():
    text = (
        "Plans renew yearly. The refund window is 30 days. "
        "It starts from the invoice date. Support answers questions."
    )
    quote, fallback = best_quote(text, "30 days from the invoice date", text)
    assert quote == "The refund window is 30 days. It starts from the invoice date."
    assert not fallback


def test_one_sentence_wins_a_tie_with_two():
    text = "The window is 30 days. Support answers questions."
    quote, _ = best_quote(text, "30 days", text)
    assert quote == "The window is 30 days."


def test_with_no_shared_word_the_first_sentences_are_kept():
    text = "Alpha beta. Gamma delta. Epsilon."
    quote, fallback = best_quote(text, "nothing in common", text)
    assert quote == "Alpha beta. Gamma delta."
    assert fallback


def test_a_candidate_missing_from_the_page_is_skipped():
    chunk = "The window is 30 days. [^1]: A note on days."
    page = "The window is 30 days. More text.\n\n[^1]: A note elsewhere."
    quote, _ = best_quote(chunk, "30 days", page)
    assert quote == "The window is 30 days."


def test_a_reference_set_converts_to_the_fixture(pages, capsys):
    assert convert(pages, "--from", str(REFERENCE)) == 0
    written = load_reference_set(pages / FILE)
    expected = load_reference_set(TAGGED / FILE)
    assert written.version == 2
    assert written.digest() == expected.digest()
    summary = json.loads(capsys.readouterr().out)
    assert summary["questions"] == 14 and summary["quotes"] == 16
    # pricing.md:0, graded 1, shares no word with the answer: kept for review
    assert summary["fallback"] == ["local-ee9cfe2e5d"]
    assert summary["stale"] == {}
    assert summary["digest"] == written.digest()
    assert written.provenance["quoted_from"]["digest"] == (
        load_reference_set(REFERENCE).digest()
    )


def test_a_work_folder_converts_like_its_reference_set(pages, tmp_path):
    work = tmp_path / "work"
    save_set(work, to_validation(load_reference_set(REFERENCE)))
    assert convert(pages, "--from", str(work), "--licence", "MIT") == 0
    assert load_reference_set(pages / FILE).digest() == (
        load_reference_set(TAGGED / FILE).digest()
    )


def test_a_work_folder_needs_a_licence(pages, tmp_path):
    work = tmp_path / "work"
    save_set(work, to_validation(load_reference_set(REFERENCE)))
    assert convert(pages, "--from", str(work)) == 2


def test_two_runs_write_the_same_bytes(pages, tmp_path):
    for name in ("first.yaml", "second.yaml"):
        target = str(tmp_path / name)
        assert convert(pages, "--from", str(REFERENCE), "--to", target) == 0
    assert (tmp_path / "first.yaml").read_bytes() == (
        tmp_path / "second.yaml"
    ).read_bytes()


def test_an_existing_file_is_kept_without_force(pages, capsys):
    (pages / FILE).write_text("keep me")
    assert convert(pages, "--from", str(REFERENCE)) == 1
    assert "--force" in capsys.readouterr().err
    assert (pages / FILE).read_text() == "keep me"
    assert convert(pages, "--from", str(REFERENCE), "--force") == 0
    assert (pages / FILE).read_text() != "keep me"


def test_a_dry_run_writes_nothing(pages):
    assert convert(pages, "--from", str(REFERENCE), "--dry-run") == 0
    assert not (pages / FILE).exists()


def test_an_unknown_chunk_id_stops_the_conversion(pages, capsys):
    (pages / "rotate-keys.md").unlink()
    assert convert(pages, "--from", str(REFERENCE)) == 2
    assert "local-2e8da1e49c" in capsys.readouterr().err
    assert not (pages / FILE).exists()


def test_stale_questions_are_measured_against_the_target_folder(pages, tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    shutil.copy(pages / "pricing.md", target)
    assert convert(pages, "--from", str(REFERENCE), "--to", str(target / FILE)) == 0
    written = load_reference_set(target / FILE)
    assert len(written.questions) == 14
