"""Campaign entries: each scenario resolves the SKOS scheme it is scored with."""

from pathlib import Path

import pytest

from duckdb_vectors.evaluation.campaign import entries_of
from duckdb_vectors.manifest import load_manifest

SCENARIO = (
    "version: 1\nprefix:\n  fields:\n    - 'concepts: $.skos.labels[*]'\nbm25: true\n"
)


def _kb(folder: Path, manifest: str) -> Path:
    folder.mkdir()
    (folder / ".skos.ttl").write_text("# a scheme\n", encoding="utf-8")
    (folder / ".duckdb-vectors.yaml").write_text(manifest, encoding="utf-8")
    return folder / ".duckdb-vectors.yaml"


def _scenario(folder: Path, text: str = SCENARIO) -> Path:
    folder.mkdir()
    path = folder / "skos-labels.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_a_scenario_takes_the_scheme_the_baseline_names(tmp_path):
    baseline = load_manifest(
        _kb(
            tmp_path / "kb",
            "version: 1\npages: .\nembeddings: local:hashing\n"
            "skos:\n  scheme: .skos.ttl\n",
        )
    )
    entries = entries_of(baseline, [_scenario(tmp_path / "scenarios")], None)
    assert entries[0].scenario.skos_scheme == str(tmp_path / "kb" / ".skos.ttl")


def test_a_scenario_takes_the_scheme_of_the_baseline_pages(tmp_path):
    baseline = load_manifest(
        _kb(tmp_path / "kb", "version: 1\npages: .\nembeddings: local:hashing\n")
    )
    entries = entries_of(baseline, [_scenario(tmp_path / "scenarios")], None)
    assert Path(entries[0].scenario.skos_scheme or "").name == ".skos.ttl"


def test_a_scenario_that_names_a_scheme_keeps_it(tmp_path):
    baseline = load_manifest(
        _kb(tmp_path / "kb", "version: 1\npages: .\nembeddings: local:hashing\n")
    )
    own = _scenario(
        tmp_path / "scenarios", SCENARIO + "skos:\n  scheme: .skos-pruned.ttl\n"
    )
    entries = entries_of(baseline, [own], None)
    assert entries[0].scenario.skos_scheme == str(
        tmp_path / "scenarios" / ".skos-pruned.ttl"
    )


def test_the_fallback_of_the_command_wins_over_the_baseline(tmp_path):
    baseline = load_manifest(
        _kb(tmp_path / "kb", "version: 1\npages: .\nembeddings: local:hashing\n")
    )
    entries = entries_of(baseline, [_scenario(tmp_path / "scenarios")], "/x.ttl")
    assert entries[0].scenario.skos_scheme == "/x.ttl"


def test_a_skos_projection_without_a_scheme_is_refused(tmp_path):
    from duckdb_vectors.evaluation.campaign import CampaignError

    folder = tmp_path / "kb"
    folder.mkdir()
    (folder / ".duckdb-vectors.yaml").write_text(
        "version: 1\npages: .\nembeddings: local:hashing\n", encoding="utf-8"
    )
    baseline = load_manifest(folder / ".duckdb-vectors.yaml")
    with pytest.raises(CampaignError, match="no SKOS scheme"):
        entries_of(baseline, [_scenario(tmp_path / "scenarios")], None)
