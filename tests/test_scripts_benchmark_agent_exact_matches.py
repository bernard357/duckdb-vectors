"""The scores of the comparison of agents on exact names (issue #191)."""

import pytest

from scripts.benchmark_agent_exact_matches import (
    QUESTIONS,
    Question,
    compare,
    expected,
    report,
    score,
)

FILES = Question(name="f", kind="files", text="?", expression=r"\bfind_me\b")
VALUES = Question(name="v", kind="values", text="?", expression=r"\bAPP_[A-Z]+\b")
ABSENT = Question(name="a", kind="absent", text="?", expression="nowhere_at_all")
MEANING = Question(name="m", kind="meaning", text="?", term="lock_timeout")


@pytest.fixture
def corpus(tmp_path):
    code = tmp_path / "src" / "duckdb_vectors"
    code.mkdir(parents=True)
    (tmp_path / "documentation").mkdir()
    (code / "notes.py").write_text("find_me()\nAPP_ONE APP_TWO\n")
    (code / "memory_notes.py").write_text("find_me_not()\n")
    (tmp_path / "documentation" / "page.md").write_text("Call `find_me`.\n")
    return tmp_path


def test_the_expected_answer_is_read_in_the_files(corpus):
    assert expected(FILES, corpus) == {"notes.py", "page.md"}
    assert expected(VALUES, corpus) == {"APP_ONE", "APP_TWO"}
    assert expected(ABSENT, corpus) == set()


@pytest.mark.parametrize(
    ("question", "answer", "right", "missed", "extra"),
    [
        (FILES, "`src/duckdb_vectors/notes.py` and page.md", True, 0, 0),
        (FILES, "Only page.md", False, 1, 0),
        (FILES, "notes.py, page.md, memory_notes.py", False, 0, 1),
        (VALUES, "APP_ONE and APP_TWO", True, 0, 0),
        (VALUES, "APP_ONE and APP_SIX", False, 1, 1),
        (ABSENT, "No file uses it. notes.py has another one.", True, 0, 0),
        (ABSENT, "It is in notes.py.", False, 0, 0),
        (MEANING, "Set `lock_timeout`.", True, 0, 0),
        (MEANING, "I do not know.", False, 0, 0),
    ],
)
def test_an_answer_is_scored(corpus, question, answer, right, missed, extra):
    result = score(question, answer, corpus)
    assert (result.right, result.missed, result.extra) == (right, missed, extra)


def _row(arm, question, number, **more):
    return {
        "arm": arm,
        "question": question.name,
        "number": number,
        "completed": True,
        "right": True,
        "missed": 0,
        "extra": 0,
        "seconds": 2.0,
        "cost_usd": 0.1,
        "calls": [["list_chunks", {}]],
        "answer": "",
        **more,
    }


def test_the_report_has_each_kind_and_a_failed_run_is_not_right():
    rows = [
        _row("new", QUESTIONS[0], 0),
        _row("new", QUESTIONS[0], 1, completed=False),
    ]
    text = report(rows)
    assert "| files | new | 1 of 2 | 0.0 | 0.0 | 1.0 | 2 | 0.100 |" in text
    assert "| all | new | 1 of 2 |" in text


def test_the_comparison_stops_at_its_cap_and_pays_no_run_twice(
    corpus, tmp_path, monkeypatch, capsys
):
    paid = []

    def run(arm, question, number, corpus):
        paid.append((arm, question.name, number))
        return _row(arm, question, number)

    monkeypatch.setattr("scripts.benchmark_agent_exact_matches.WORK", tmp_path)
    monkeypatch.setattr("scripts.benchmark_agent_exact_matches.run", run)
    compare(corpus, runs=1, max_usd=0.45, workers=1)
    assert len(paid) == 5
    compare(corpus, runs=1, max_usd=100, workers=1)
    assert len(paid) == len(set(paid)) == 3 * len(QUESTIONS)
    assert "30 runs of 30" in capsys.readouterr().out
