"""compare-results: two result files of evaluate-retrieval, on shared questions."""

import json

import pytest
from typer.testing import CliRunner

from duckdb_vectors.cli import app

# Plain, wide output: on CI Rich colours and wraps errors.
runner = CliRunner(env={"NO_COLOR": "1", "COLUMNS": "200", "TERM": "dumb"})


def _results(path, items: dict[str, float]):
    """A result file with one score per question, the same in both modes."""
    scores = list(items.values())
    row = {"k": {"10": {"scores": scores, "ndcg_scores": scores}}}
    report = {
        "items": list(items),
        "conditions": {"baseline": {"vector": row, "hybrid": row}},
    }
    path.write_text(json.dumps(report))
    return str(path)


def test_two_result_files_are_compared_on_their_shared_questions(tmp_path):
    base = _results(tmp_path / "base.json", {"a": 0.0, "b": 1.0, "only-base": 1.0})
    other = _results(tmp_path / "other.json", {"b": 1.0, "a": 1.0, "only-other": 0.0})
    result = runner.invoke(app, ["compare-results", base, other])
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["shared_items"] == 2
    row = report["comparisons"]["baseline"]["hybrid"]["10"]["all"]
    assert (row["queries"], row["base_failure"], row["failure"]) == (2, 0.5, 0.0)
    header, *rows = result.stderr.splitlines()
    assert "95% interval" in header
    assert [line.split()[:5] for line in rows] == [
        ["baseline", mode, "all", "2", "0.500"] for mode in ("vector", "hybrid")
    ]


@pytest.mark.parametrize(
    ("other", "message"),
    [(None, "not a file"), ({"z": 1.0}, "share no item")],
)
def test_result_files_that_cannot_be_compared_are_refused(tmp_path, other, message):
    base = _results(tmp_path / "base.json", {"a": 1.0})
    path = tmp_path / "other.json"
    if other:
        _results(path, other)
    result = runner.invoke(app, ["compare-results", base, str(path)])
    assert result.exit_code == 2
    assert message in result.output
