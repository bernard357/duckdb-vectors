"""Non-regression tests for PDF ingestion over real documents.

The fixtures under ``fixtures/pdf/`` are born-digital PDFs with a committed
companion ``*.md`` baseline produced by ``scripts/transcode_pdf_fixtures.py``.
Each test re-runs the real :class:`PdfChunker` and asserts its output still
reconstructs the committed markdown, so any drift in text extraction,
windowing, or page handling is caught. The image-only ``synthetic-scanned.pdf``
runs the real RapidOCR engine, and so loads ``onnxruntime``: it is the smoke
test of the native OCR stack on every CI runner, Windows included (#111). The
routing of the OCR fallback is covered by the stubbed unit tests in
``tests/test_duckdb_vectors_chunkers_pdf.py``.

The suite skips cleanly when the PDF dependencies are not installed.
"""

import sys
from pathlib import Path

import pytest

from duckdb_vectors.locator import local_path

pytest.importorskip("pypdf")

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = REPO_ROOT / "fixtures" / "pdf"

# Reuse the transcoder so the baseline and the assertion share one code path.
sys.path.insert(0, str(REPO_ROOT / "scripts"))
from transcode_pdf_fixtures import transcode  # noqa: E402

pytestmark = pytest.mark.slow

# The synthetic scanned fixture exercises the OCR path; OCR output is not
# byte-stable across engine versions, so it is excluded from the exact-match
# baseline test and covered by a token-recovery test instead.
_OCR_FIXTURE = FIXTURE_DIR / "synthetic-scanned.pdf"
_PDFS = sorted(FIXTURE_DIR.glob("*.pdf"))
_BORN_DIGITAL = [p for p in _PDFS if p != _OCR_FIXTURE]

# Marker tokens rendered into the synthetic scanned fixture (see
# scripts/make_ocr_fixture.py); robust enough to assert OCR recovered them.
_OCR_TOKENS = ("esrs", "alpha", "bravo", "charlie", "delta", "echo")


def test_fixture_pdfs_present():
    """The committed born-digital fixtures and their baselines must exist."""
    assert _BORN_DIGITAL, f"no born-digital PDF fixtures under {FIXTURE_DIR}"
    for pdf in _BORN_DIGITAL:
        assert pdf.with_suffix(".md").exists(), (
            f"missing companion baseline for {pdf.name}; regenerate with "
            "scripts/transcode_pdf_fixtures.py"
        )


@pytest.mark.parametrize("pdf", _BORN_DIGITAL, ids=[p.stem for p in _BORN_DIGITAL])
def test_pdf_ingestion_matches_baseline(pdf: Path):
    """Re-ingesting each born-digital PDF reproduces its markdown baseline."""
    expected = pdf.with_suffix(".md").read_text(encoding="utf-8")
    assert transcode(pdf) == expected, (
        f"{pdf.name} ingestion drifted from its baseline; if the change is "
        "intended, regenerate with scripts/transcode_pdf_fixtures.py"
    )


def test_scanned_pdf_ocr_recovers_marker_tokens():
    """The synthetic image-only fixture routes through OCR and recovers text."""
    if not _OCR_FIXTURE.exists():
        pytest.skip("synthetic OCR fixture absent; run scripts/make_ocr_fixture.py")
    from duckdb_vectors.chunkers.pdf import PdfChunker

    chunker = PdfChunker()
    chunker.begin_indexing()
    try:
        chunks = list(chunker.chunk_file(_OCR_FIXTURE))
    finally:
        chunker.end_indexing()

    assert chunks, "OCR produced no chunks for the scanned fixture"
    recovered = " ".join(c.text for c in chunks).lower()
    missing = [tok for tok in _OCR_TOKENS if tok not in recovered]
    assert not missing, f"OCR did not recover expected tokens: {missing}"


@pytest.mark.parametrize("pdf", _PDFS, ids=[p.stem for p in _PDFS])
def test_pdf_chunks_carry_page_metadata(pdf: Path):
    """Every chunk records a 1-based page and a page-scoped id."""
    from duckdb_vectors.chunkers.pdf import PdfChunker

    chunker = PdfChunker()
    chunker.begin_indexing()
    try:
        chunks = list(chunker.chunk_file(pdf))
    finally:
        chunker.end_indexing()

    assert chunks, f"{pdf.name} produced no chunks"
    pages = [chunk.metadata["page"] for chunk in chunks]
    assert pages == sorted(pages), "pages must be emitted in order"
    assert min(pages) == 1
    for chunk in chunks:
        page = chunk.metadata["page"]
        local = chunk.metadata["local_pos"]
        assert chunk.chunk_id == f"{local_path(chunk.locator)}#p{page}:{local}"


_KIM = FIXTURE_DIR / "20121128-(kim)-Top11ThingsToKnowAboutDevOps.pdf"


_FOOTER = "The Top 11 Things You Need To Know About DevOps - v1.0"


@pytest.mark.parametrize(("drop", "matches"), [(True, 3), (False, 22)])
def test_keyword_search_matches_the_footer_only_when_it_is_kept(
    tmp_path, drop, matches
):
    """The footer names the site on all 22 pages; three pages also link it."""
    from duckdb_vectors.chunkers.pdf import PdfChunker
    from duckdb_vectors.indexer import index_folder
    from duckdb_vectors.store import VectorStore

    folder = tmp_path / "pdf"
    folder.mkdir()
    (folder / _KIM.name).write_bytes(_KIM.read_bytes())
    store = VectorStore(db_path=str(tmp_path / "kim.duckdb"), backend="hashing")
    try:
        index_folder(store, folder, chunker=PdfChunker(drop_repeated_lines=drop))
        results = store.query("itrevolution.com", top_k=50)
    finally:
        store.close()
    matched = [result.chunk for result in results if result.text_rank is not None]
    assert len(matched) == matches
    assert all((_FOOTER in chunk.text) is not drop for chunk in matched)
