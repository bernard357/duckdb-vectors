"""Write an offline context for every section or page of a knowledge base.

This is Anthropic's Contextual Retrieval moved upstream: a language model reads
each page once and writes, for each of its sections, the short context that
situates the section within the page. The prompt is Anthropic's, word for word.
The contexts are stored in the sidematter file next to the page
(``page.md.sidematter.yaml``), or with ``--write-to frontmatter`` in the page's
own front matter, under the reserved ``sections`` mapping keyed by
``section_path``::

    sections:
      setup/retries:
        retrieval:
          context: The retry settings of the Cedar deployment runbook ...

The Markdown chunker merges each entry into that section's chunks, so the
context is indexed like any other tag, with ``--tag-field "context:
$.retrieval.context"`` (and ``--tag-bm25`` for the keyword index). No model runs at
chunking or indexing time. The page is sent once as a cached prompt prefix and
then read from the cache for its other sections. Answers are cached on disk by
content, so a re-run costs nothing and an edited page costs one page.

    $ make kb-context KB=path/to/pages WORK=tmp/kb/work
    $ .venv/bin/python -m scripts.kb_context FOLDER --work DIR [--dry-run]
    $ make kb-context KB=path/to/pages KB_ARGS="--from-pack PACK"  # no model

A PDF file is read through ``PdfChunker``, text layer or local OCR, and gets one
context per page under ``pages.<n>.retrieval.context`` of its sidematter file,
keyed by the 1-based page number. A PDF has no front matter, so its contexts go
to the sidematter even with ``--write-to frontmatter``. Its ``crc`` is the CRC32
of the file bytes. The PDF itself is never modified.

The script rewrites the ``sections``, ``pages`` and ``crc`` keys of the file it
writes to and nothing else; it never commits. Review the change before committing it.
"""

import argparse
import gzip
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from development.curation import (
    CRC_KEY,
    DEFAULT_MODEL,
    DEFAULT_REGION,
    LEGACY_NAMESPACE,
    NAMESPACE,
    TARGETS,
    AnswerCache,
    BatchQueue,
    Deferred,
    Model,
    document_crc,
    documents,
    is_current,
    is_pdf,
    load_prompt,
    page_crc,
    pdf_is_current,
    pdf_page_texts,
    read_front_matter,
    read_target,
    set_crc,
    set_front_matter_key,
    split_front_matter,
    target_for,
    write_json,
    write_sidematter,
)
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.sidematter import page_entries

PROMPT = "contextual-header"
FIELD = "context"
_SPLIT = "Here is the chunk we want to situate"


def blocks_for(document: str, section: str) -> list[dict]:
    """The user message: the page (a cacheable prefix), then the section."""
    text = load_prompt(PROMPT).render(document=document, chunk=section)
    head, marker, tail = text.partition(_SPLIT)
    return [
        {"text": head.rstrip()},
        {"cachePoint": {"type": "default"}},
        {"text": marker + tail},
    ]


def page_sections(chunker: MarkdownChunker, text: str) -> dict[str, str]:
    """``{section_path: body}``; repeated paths are joined, in page order."""
    bodies: dict[str, list[str]] = {}
    for path, _, body in chunker.sections(text):
        bodies.setdefault(path, []).append(body)
    return {path: "\n\n".join(parts) for path, parts in bodies.items()}


def window(document: str, ordered: list[str], index: int, limit: int) -> str:
    """A stand-in for a page longer than ``limit`` characters.

    The opening of the page (half the budget), then the section and its
    neighbours (the other half), so the model still sees what the page is
    about and where the section sits. Without caching across sections, this
    bounds the cost of very long pages, at the price of a partial view.
    """
    half = limit // 2
    near = "\n\n".join(ordered[max(0, index - 1) : index + 2])
    if len(near) > half:
        start = near.find(ordered[index][:200])
        near = near[max(0, start - half // 4) :][:half]
    return f"{document[:half]}\n\n[...]\n\n{near}"


def contexts_for_units(
    units: dict[str, str],
    model: Model,
    cache: AnswerCache,
    max_document_chars: int | None = None,
    document: str | None = None,
) -> dict[str, str]:
    """The context of every unit (a section, or a PDF page), cached by content.

    ``units`` maps a key to its text, in document order. The whole document is
    ``document``, or the units joined when it is not given; with
    ``max_document_chars``, a longer one is replaced, for each
    unit, by its opening and the unit's neighbourhood (see :func:`window`).
    """
    prompt = load_prompt(PROMPT)
    full = document if document is not None else "\n\n".join(units.values()).strip()
    ordered = list(units.values())
    result: dict[str, str] = {}
    for index, (key_name, unit) in enumerate(units.items()):
        document = full
        if max_document_chars and len(full) > max_document_chars:
            document = window(full, ordered, index, max_document_chars)
        key = cache.key(prompt.name, prompt.version, model.model_id, document, unit)
        answer = cache.get(key)
        if answer is None:
            try:
                text = model(prompt.system, blocks_for(document, unit), 300)
            except Deferred:
                continue  # queued for a batch job; the page stays incomplete
            answer = cache.put(key, text)
        result[key_name] = " ".join(str(answer).split())
    return result


def contexts_for_page(
    text: str,
    chunker: MarkdownChunker,
    model: Model,
    cache: AnswerCache,
    max_document_chars: int | None = None,
) -> dict[str, str]:
    """The context of every section of one page, cached by content.

    With ``max_document_chars``, a longer page is replaced, for each section,
    by its opening and the section's neighbourhood (see :func:`window`).
    """
    _, body = split_front_matter(text)
    sections = page_sections(chunker, text)
    return contexts_for_units(
        sections, model, cache, max_document_chars, document=body.strip()
    )


def contexts_for_pdf(
    path: Path,
    model: Model,
    cache: AnswerCache,
    max_document_chars: int | None = None,
) -> dict[str, str]:
    """The context of every page of a PDF, keyed by its 1-based page number.

    The model reads the text of the whole document, page order kept, and the
    page to situate. A page with no text gets no context.
    """
    texts = {
        str(number): text.strip()
        for number, text in pdf_page_texts(path).items()
        if text.strip()
    }
    return contexts_for_units(texts, model, cache, max_document_chars)


def merge_sections(
    front: dict, contexts: dict[str, str], key: str = "sections"
) -> dict:
    """The ``sections`` mapping with ``retrieval.context`` per section.

    ``key`` is ``pages`` for a PDF, whose entries are keyed by page number.

    Other keys of existing entries are kept; contexts of sections that no
    longer exist are dropped. A context left under the legacy ``llm`` key is
    removed, and so is that key once empty.
    """
    existing = front.get(key)
    merged: dict = {}
    if isinstance(existing, dict):
        for path, entry in existing.items():
            if not isinstance(entry, dict):
                continue
            entry = dict(entry)
            for key in (NAMESPACE, LEGACY_NAMESPACE):
                if not isinstance(entry.get(key), dict):
                    continue
                block = dict(entry[key])
                block.pop(FIELD, None)
                if block:
                    entry[key] = block
                else:
                    entry.pop(key)
            if entry:
                merged[str(path)] = entry
    for path, context in contexts.items():
        entry = dict(merged.get(path, {}))
        entry[NAMESPACE] = {**dict(entry.get(NAMESPACE) or {}), FIELD: context}
        merged[path] = entry
    return merged


def _page_order(item: tuple[str, dict]) -> tuple[int, str]:
    """Sort key of a ``pages`` entry: page numbers first, in numeric order."""
    key = item[0]
    return (int(key), "") if key.isdigit() else (10**9, key)


def contextualize_folder(
    folder: Path,
    model: Model,
    cache: AnswerCache,
    workers: int = 8,
    max_document_chars: int | None = None,
    force: bool = False,
    target: str = "sidematter",
) -> dict[str, dict[str, str]]:
    """``{document: {section_path or page: context}}`` for the folder.

    The documents are Markdown pages and PDF files. One whose ``crc`` matches
    its text (the file bytes for a PDF) and that already has all its contexts is
    left out, unless ``force``: it was tagged for this text already. The ``crc``
    and the contexts are read from ``target``, the file the contexts are written
    to; a PDF always uses its sidematter.
    """
    files = documents(folder)

    def one(path: Path) -> dict[str, str] | None:
        if is_pdf(path):
            if not force and pdf_is_up_to_date(path):
                return None
            return contexts_for_pdf(path, model, cache, max_document_chars)
        text = path.read_text(encoding="utf-8")
        chunker = MarkdownChunker()
        try:
            if not force and page_is_current(path, text, chunker, target):
                return None
            return contexts_for_page(text, chunker, model, cache, max_document_chars)
        finally:
            chunker.end_indexing()

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(one, files))
    return {
        str(path.relative_to(folder)): contexts
        for path, contexts in zip(files, results, strict=True)
        if contexts is not None
    }


def pdf_page_count(path: Path) -> int:
    """The number of pages of a PDF, read without any OCR."""
    import pypdf

    return len(pypdf.PdfReader(str(path)).pages)


def pdf_is_up_to_date(path: Path) -> bool:
    """Whether the sidematter ``crc`` matches the file and every page has a context.

    A page with no text never gets a context, so a PDF with one is read again on
    each run; the answer cache keeps that free of model calls.
    """
    meta = read_target(path, "sidematter")
    entries = page_entries(meta.get("pages"), str(path))
    complete = all(
        isinstance(entry.get(NAMESPACE), dict) and entry[NAMESPACE].get(FIELD)
        for entry in (entries.get(n, {}) for n in range(1, pdf_page_count(path) + 1))
    )
    return pdf_is_current(path, complete, str(meta.get(CRC_KEY, "")))


def page_is_current(
    path: Path, text: str, chunker: MarkdownChunker, target: str
) -> bool:
    """Whether the crc in ``target`` matches and every section has a context."""
    meta = read_target(path, target)
    complete = has_all_contexts(chunker, text, meta)
    if target == "sidematter":
        return is_current(text, complete, str(meta.get(CRC_KEY, "")))
    return is_current(text, complete)


def has_all_contexts(
    chunker: MarkdownChunker, text: str, meta: dict | None = None
) -> bool:
    """Whether every section of the page has a context in ``meta``.

    ``meta`` is the mapping read from the file the contexts live in; it
    defaults to the page's front matter.
    """
    if meta is None:
        meta = read_front_matter(text)
    sections = meta.get("sections")
    if not isinstance(sections, dict):
        return False
    for path in page_sections(chunker, text):
        entry = sections.get(path)
        block = entry.get(NAMESPACE) if isinstance(entry, dict) else None
        if not isinstance(block, dict) or not block.get(FIELD):
            return False
    return True


def stale_pages(folder: Path, target: str = "sidematter") -> list[str]:
    """Documents whose ``crc`` in ``target`` is missing or differs from the text."""
    stale = []
    for path in documents(folder):
        stored = read_target(path, target_for(path, target)).get(CRC_KEY)
        stored = "" if stored is None else str(stored)
        if is_pdf(path):
            current = pdf_is_current(path, True, stored)
        else:
            current = is_current(path.read_text(encoding="utf-8"), True, stored)
        if not current:
            stale.append(str(path.relative_to(folder)))
    return stale


def apply_contexts(
    folder: Path,
    contexts: dict[str, dict[str, str]],
    stamp: bool = True,
    target: str = "sidematter",
) -> int:
    """Write the contexts into ``target``; returns the files changed.

    ``target`` is ``sidematter``, the file next to each page, or ``frontmatter``,
    the page itself; a PDF always gets its sidematter, under ``pages``. With
    ``stamp``, the ``crc`` of the page body (the file bytes of a PDF) is written
    with them. A pack is not stamped: its contexts were not written for the
    text in this folder.
    """
    changed = 0
    for name, page_contexts in contexts.items():
        path = folder / name
        if is_pdf(path):
            merged = merge_sections(
                read_target(path, "sidematter"), page_contexts, "pages"
            )
            merged = {int(k): v for k, v in sorted(merged.items(), key=_page_order)}
            values = {"pages": merged or None}
            if stamp:
                values[CRC_KEY] = document_crc(path)
            changed += write_sidematter(path, values)
            continue
        text = path.read_text(encoding="utf-8")
        if target == "sidematter":
            merged = merge_sections(read_target(path, target), page_contexts)
            values = {"sections": merged or None}
            if stamp:
                values[CRC_KEY] = page_crc(text)
            changed += write_sidematter(path, values)
            continue
        merged = merge_sections(read_front_matter(text), page_contexts)
        updated = set_front_matter_key(text, "sections", merged or None)
        if stamp:
            updated = set_crc(updated)
        if updated != text:
            path.write_text(updated, encoding="utf-8")
            changed += 1
    return changed


def load_pack(path: Path) -> dict:
    """Read a context pack: a ``contexts.json`` from an earlier run, maybe gzipped."""
    raw = path.read_bytes()
    if path.suffix == ".gz":
        raw = gzip.decompress(raw)
    return json.loads(raw)


def apply_pack(
    folder: Path,
    work: Path,
    pack_path: Path,
    dry_run: bool,
    target: str = "sidematter",
) -> int:
    """Write the contexts of a pack into the pages, with no model call.

    Every page, section and PDF page of the pack has to exist in ``folder``, else
    nothing is written: a pack applied to other pages would index stale contexts.
    """
    pack = load_pack(pack_path)
    contexts: dict[str, dict[str, str]] = pack["contexts"]
    chunker = MarkdownChunker()
    missing = []
    for name, page_contexts in contexts.items():
        path = folder / name
        if not path.is_file():
            missing.append(name)
            continue
        if is_pdf(path):
            known = {str(n) for n in range(1, pdf_page_count(path) + 1)}
        else:
            known = set(page_sections(chunker, path.read_text(encoding="utf-8")))
        missing += [f"{name}#{s}" for s in page_contexts if s not in known]
    if missing:
        print(
            f"{len(missing)} pages or sections of {pack_path} are not in {folder}, "
            f"for example {missing[0]}; nothing written",
            file=sys.stderr,
        )
        return 1
    report = {key: value for key, value in pack.items() if key != "contexts"}
    report["pack"] = str(pack_path)
    write_json(work / "contexts.json", pack)
    if not dry_run:
        report["pages_changed"] = apply_contexts(
            folder, contexts, stamp=False, target=target
        )
    write_json(work / "context-report.json", report)
    print(report, file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--work", type=Path, default=Path("tmp/kb"))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--region", default=DEFAULT_REGION)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument(
        "--max-document-chars",
        type=int,
        default=None,
        help="for longer pages, send the opening and the section's neighbours "
        "instead of the whole page (bounds the cost of very long pages)",
    )
    parser.add_argument(
        "--batch",
        action="store_true",
        help="queue unanswered requests for a Bedrock batch job (scripts/kb_batch.py)"
        " instead of calling the model; write the pages once all are answered",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="write the contexts to WORK/contexts.json only, not into the pages",
    )
    parser.add_argument(
        "--write-to",
        choices=TARGETS,
        default="sidematter",
        help="where the contexts and the crc go: the sidematter file next to each "
        "page (default) or the page's own front matter",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="ignore the page 'crc' and write the contexts of every page again",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="list the pages whose 'crc' is missing or no longer matches the "
        "text, with no model call; exit 1 if there are any",
    )
    parser.add_argument(
        "--from-pack",
        type=Path,
        default=None,
        metavar="PACK",
        help="apply the contexts of an earlier run (a contexts.json, maybe "
        "gzipped, e.g. fixtures/benchmarks/) instead of calling the model",
    )
    args = parser.parse_args(argv)
    if args.from_pack is not None:
        return apply_pack(
            args.folder, args.work, args.from_pack, args.dry_run, args.write_to
        )
    if args.check:
        stale = stale_pages(args.folder, args.write_to)
        for name in stale:
            print(name)
        print(f"{len(stale)} pages without a current crc", file=sys.stderr)
        return 1 if stale else 0
    queue = BatchQueue(args.work / "batch") if args.batch else None
    model = Model(args.model, args.region, batch=queue)
    cache = AnswerCache(args.work / "cache" / "context", model.usage)
    contexts = contextualize_folder(
        args.folder,
        model,
        cache,
        args.workers,
        args.max_document_chars,
        args.force,
        args.write_to,
    )
    sizes = sorted(
        len(text.split()) for page in contexts.values() for text in page.values()
    )
    report = {
        "prompt": f"{PROMPT}.v{load_prompt(PROMPT).version}",
        "model": args.model,
        "pages": len(contexts),
        "sections": len(sizes),
        "median_words": sizes[len(sizes) // 2] if sizes else 0,
        "max_document_chars": args.max_document_chars,
        "usage": model.usage.report(),
    }
    if queue is not None and queue.deferred:
        waiting = queue.save()
        print(
            f"{queue.deferred} sections deferred; {waiting} requests wait in "
            f"{queue.directory}. Run scripts/kb_batch.py submit, then fetch, then "
            "this command again.",
            file=sys.stderr,
        )
        return 3
    write_json(args.work / "contexts.json", {**report, "contexts": contexts})
    if not args.dry_run:
        report["pages_changed"] = apply_contexts(
            args.folder, contexts, target=args.write_to
        )
    write_json(args.work / "context-report.json", report)
    print(report, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
