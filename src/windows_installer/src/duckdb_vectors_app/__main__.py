"""Entry point of the packaged ``duckdb-vectors`` command.

It uses the models shipped beside it, in ``models/``, and turns the offline
mode on, as defaults only: a flag, a ``DUCKDB_VECTORS_*`` variable or a
manifest key still wins. DuckDB loads its extensions from ``extensions/``, so
that ``INSTALL`` needs no network (#118). ``--selfcheck PDF`` is for the release
workflow: it indexes a Markdown file with the ``hashing`` embedder, loads each
bundled DuckDB extension, then loads onnxruntime and reads one page of ``PDF``
with OCR.

An endpoint agent can inject an old ``msvcp140.dll`` into the process, and
Windows then gives it to every module that asks for that name (#148). The
command warns on stderr when this copy does not come from the program folder,
and prints the Python stack if it crashes: the ``._pth`` file of the app makes
Python ignore ``PYTHONFAULTHANDLER``. ``--selfcheck PDF --preload DLL`` loads
``DLL`` first, to reproduce such an injection.
"""

import faulthandler
import ntpath
import sys
from collections.abc import Callable
from pathlib import Path

MODELS = Path(__file__).resolve().parent / "models"
EXTENSIONS = Path(__file__).resolve().parent / "extensions"
# The folder of the executable: app/duckdb_vectors_app/__main__.py is two levels
# below it.
BUNDLE = Path(__file__).resolve().parents[2]
RUNTIME = "msvcp140.dll"
HELP = (
    "https://bernard357.github.io/duckdb-vectors/"
    "setup-windows-offline-procedure#foreign-runtime"
)


def loaded_runtime() -> str | None:
    """The path of the msvcp140.dll in the process, or None if there is none."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel.GetModuleHandleW.restype = wintypes.HMODULE
    kernel.GetModuleFileNameW.argtypes = [
        wintypes.HMODULE,
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    handle = kernel.GetModuleHandleW(RUNTIME)
    if not handle:
        return None
    buffer = ctypes.create_unicode_buffer(32768)
    kernel.GetModuleFileNameW(handle, buffer, len(buffer))
    return buffer.value


def _folder(path: str) -> str:
    # ntpath reads both separators, on any system.
    return ntpath.normpath(ntpath.dirname(path)).casefold()


def warn_foreign_runtime(
    runtime: Callable[[], str | None] = loaded_runtime,
) -> str | None:
    """Warn on stderr when msvcp140.dll comes from outside the program folder."""
    path = runtime()
    if path is None or _folder(path) == _folder(str(BUNDLE / RUNTIME)):
        return None
    print(
        f"warning: {RUNTIME} is loaded from {ntpath.dirname(path)}, not from the "
        f"program folder; a module built for a newer runtime may crash. {HELP}",
        file=sys.stderr,
    )
    return path


def selfcheck_arguments(argv: list[str]) -> tuple[str, str | None] | None:
    """``(PDF, DLL)`` for ``--selfcheck PDF [--preload DLL]``, else None."""
    if len(argv) == 3 and argv[1] == "--selfcheck":
        return argv[2], None
    if len(argv) == 5 and argv[1] == "--selfcheck" and argv[3] == "--preload":
        return argv[2], argv[4]
    return None


def _load(path: str) -> None:
    import ctypes

    ctypes.WinDLL(path)  # type: ignore[attr-defined]


def preload(
    dll: str,
    load: Callable[[str], object] = _load,
    loaded_runtime: Callable[[], str | None] = loaded_runtime,
) -> int:
    """Load ``dll`` as an injected runtime would be, and check that it took."""
    load(dll)
    path = loaded_runtime()
    print("msvcp140", path)
    if (path or "").casefold() != dll.casefold():
        print(f"the preload of {dll} did not take: {path} came first")
        return 3
    return 0


def index_markdown(folder: Path) -> int:
    """Index one Markdown file with ``hashing``, and load each DuckDB extension."""
    from duckdb_vectors import extensions
    from duckdb_vectors.cli import app

    if EXTENSIONS.is_dir():
        extensions.use_bundled_extensions(EXTENSIONS)
    documents = folder / "documents"
    documents.mkdir(parents=True, exist_ok=True)
    (documents / "check.md").write_text(
        "# Self-check\n\nA Markdown page, indexed with the hashing embedder.\n",
        encoding="utf-8",
    )
    database = str(folder / "check.duckdb")
    app(
        ["index", str(documents), "--database", database, "--embeddings", "hashing"],
        prog_name="duckdb-vectors",
        standalone_mode=False,
    )
    con = extensions.connect(database)
    try:
        names = [name for name, _ in extensions.EXTENSIONS]
        for name in names:
            con.execute(f"LOAD {name}")
    finally:
        con.close()
    print("extensions loaded:", ", ".join(names))
    return 0


def selfcheck(pdf: str) -> int:
    """Check the paths that an injected runtime broke: index, DuckDB, then OCR."""
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        index_markdown(Path(folder))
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
    faulthandler.enable()
    check = selfcheck_arguments(sys.argv)
    if check:
        pdf, dll = check
        if dll:
            code = preload(dll)
            if code:
                sys.exit(code)
        sys.exit(selfcheck(pdf))
    warn_foreign_runtime()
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
