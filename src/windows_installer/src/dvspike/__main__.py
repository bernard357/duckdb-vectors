"""Entry point: ``selfcheck`` runs the spike checks, anything else is the CLI."""

import sys


def selfcheck(pdf: str) -> int:
    import onnxruntime

    print("onnxruntime", onnxruntime.__version__, onnxruntime.get_available_providers())
    import pypdfium2
    from rapidocr_onnxruntime import RapidOCR

    page = pypdfium2.PdfDocument(pdf)[0]
    image = page.render(scale=2).to_numpy()
    result, _ = RapidOCR()(image)
    text = " ".join(line[1] for line in result or [])
    print("ocr", len(result or []), "lines:", text[:120])
    return 0 if text else 1


def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] == "selfcheck":
        sys.exit(selfcheck(sys.argv[2]))
    from duckdb_vectors.cli import main as cli

    sys.argv[0] = "duckdb-vectors"
    cli()


if __name__ == "__main__":
    main()
