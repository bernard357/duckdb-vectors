"""Entry point of the packaged ``duckdb-vectors`` command.

It uses the models shipped beside it, in ``models/``, and turns the offline
mode on, as defaults only: a flag, a ``DUCKDB_VECTORS_*`` variable or a
manifest key still wins. DuckDB loads its extensions from ``extensions/``, so
that ``INSTALL`` needs no network (#118). ``--selfcheck PDF`` is for the release
workflow: it loads onnxruntime and reads one page of ``PDF`` with OCR.
"""

import sys
from pathlib import Path

MODELS = Path(__file__).resolve().parent / "models"
EXTENSIONS = Path(__file__).resolve().parent / "extensions"


def selfcheck(pdf: str) -> int:
    """Print the providers of onnxruntime and the OCR text of the first page."""
    import onnxruntime
    import pypdfium2
    from rapidocr_onnxruntime import RapidOCR

    print("onnxruntime", onnxruntime.__version__, onnxruntime.get_available_providers())
    page = pypdfium2.PdfDocument(pdf)[0]
    result, _ = RapidOCR()(page.render(scale=2).to_numpy())
    text = " ".join(line[1] for line in result or [])
    print("ocr", len(result or []), "lines:", text[:120])
    print("models", MODELS if MODELS.is_dir() else "none")
    print("extensions", EXTENSIONS if EXTENSIONS.is_dir() else "none")
    return 0 if text else 1


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--selfcheck":
        sys.exit(selfcheck(sys.argv[2]))
    from duckdb_vectors.cli import main as cli
    from duckdb_vectors.config import use_bundled_models
    from duckdb_vectors.extensions import use_bundled_extensions

    if MODELS.is_dir():
        use_bundled_models(MODELS)
    if EXTENSIONS.is_dir():
        use_bundled_extensions(EXTENSIONS)
    cli(prog_name="duckdb-vectors")


if __name__ == "__main__":
    main()
