"""Concept subjects: matching per section and per PDF page, ownership, refresh."""

import logging
import shutil
from pathlib import Path

import yaml

from duckdb_vectors.annotation.skos import (
    apply_subjects,
    merge_subjects,
    stale_subjects,
)
from duckdb_vectors.chunkers.sidematter import read_sidematter
from duckdb_vectors.skos import load_scheme

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = ROOT / "fixtures" / "skos-expected" / "subjects.yaml"
DEVOPS_PDF = (
    ROOT / "fixtures" / "pdf" / "20121128-(kim)-Top11ThingsToKnowAboutDevOps.pdf"
)


def _subjects(folder: Path) -> dict:
    found: dict = {}
    for page in sorted(folder.glob("*.md")):
        sections = read_sidematter(page).get("sections") or {}
        entries = {
            path: entry["skos"]["subject"]
            for path, entry in sections.items()
            if isinstance(entry.get("skos"), dict) and entry["skos"].get("subject")
        }
        if entries:
            found[page.name] = entries
    return found


def test_annotate_writes_the_expected_subjects(skos_kb):
    scheme = load_scheme(skos_kb / ".skos.ttl")
    assert apply_subjects(skos_kb, scheme) == 4
    assert _subjects(skos_kb) == yaml.safe_load(EXPECTED.read_text())


def test_page_level_subjects_and_other_keys_are_kept(skos_kb):
    (skos_kb / "servers.md.sidematter.yaml").write_text(
        "skos:\n  subject: [kb:practice]\n"
        "sections:\n  servers/delivery:\n    breadcrumbs: Servers\n"
    )
    apply_subjects(skos_kb, load_scheme(skos_kb / ".skos.ttl"))
    side = read_sidematter(skos_kb / "servers.md")
    assert side["skos"] == {"subject": ["kb:practice"]}
    assert side["sections"]["servers/delivery"] == {"breadcrumbs": "Servers"}


def test_shared_labels_are_reported(skos_kb, caplog):
    with caplog.at_level(logging.WARNING):
        apply_subjects(skos_kb, load_scheme(skos_kb / ".skos.ttl"))
    assert "match none: pipeline" in caplog.text


def test_a_second_run_changes_no_file(skos_kb):
    scheme = load_scheme(skos_kb / ".skos.ttl")
    apply_subjects(skos_kb, scheme)
    assert apply_subjects(skos_kb, scheme) == 0
    assert stale_subjects(skos_kb, scheme) == []


def test_a_scheme_edit_makes_pages_stale(skos_kb):
    apply_subjects(skos_kb, load_scheme(skos_kb / ".skos.ttl"))
    ttl = skos_kb / ".skos.ttl"
    ttl.write_text(ttl.read_text().replace('"Parquet"@en', '"Apache Parquet"@en'))
    scheme = load_scheme(ttl)
    assert stale_subjects(skos_kb, scheme) == ["storage.md"]
    apply_subjects(skos_kb, scheme)
    assert stale_subjects(skos_kb, scheme) == []
    sections = read_sidematter(skos_kb / "storage.md")["sections"]
    assert "storage/columnar-exports" not in sections


def test_merge_drops_old_subjects_and_empty_entries():
    existing = {
        "a": {"skos": {"subject": ["kb:x"]}},
        "b": {"skos": {"subject": ["kb:y"], "note": "kept"}, "notes": "n"},
    }
    assert merge_subjects(existing, {"c": ["kb:z"]}) == {
        "b": {"skos": {"note": "kept"}, "notes": "n"},
        "c": {"skos": {"subject": ["kb:z"]}},
    }


def test_pdf_pages_get_their_subjects(skos_kb):
    shutil.copy(DEVOPS_PDF, skos_kb / "devops.pdf")
    scheme = load_scheme(skos_kb / ".skos.ttl")
    apply_subjects(skos_kb, scheme)
    pages = read_sidematter(skos_kb / "devops.pdf")["pages"]
    assert pages[1]["skos"]["subject"] == ["kb:devops"]
    assert any("kb:itil" in entry["skos"]["subject"] for entry in pages.values())
    assert list(pages) == sorted(pages)
    assert "devops.pdf" not in stale_subjects(skos_kb, scheme)


def _garden(folder: Path) -> Path:
    folder.mkdir()
    (folder / ".skos.ttl").write_text(
        "@prefix skos: <http://www.w3.org/2004/02/skos/core#> .\n"
        "@prefix kb: <urn:local:garden:> .\n"
        "kb:eau a skos:Concept ; skos:prefLabel 'Eau'@fr .\n"
        "kb:pluie a skos:Concept ; skos:prefLabel 'Pluie'@fr .\n",
        encoding="utf-8",
    )
    (folder / ".skos.yaml").write_text("language: fr\n", encoding="utf-8")
    (folder / "page.md").write_text(
        "# Jardin\n\n## Arroser\n\nDe l'eau le soir.\n\n"
        "## Pluie\n\nLa pluie apporte de l'eau.\n\n"
        "## Sol\n\nUn sol vivant.\n\n## Semis\n\nSemer en mars.\n",
        encoding="utf-8",
    )
    return folder


def test_concept_shares_count_the_sections_each_concept_tags(tmp_path):
    from duckdb_vectors.annotation.skos import concept_shares

    folder = _garden(tmp_path / "garden")
    sections, counts = concept_shares(folder, load_scheme(folder / ".skos.ttl"))
    assert sections == 4
    assert counts == {"kb:eau": 2, "kb:pluie": 1}
