"""Write a context for every section of a page and every page of a PDF file.

This is Anthropic's Contextual Retrieval moved upstream: a language model reads
each page once and writes, for each of its sections, the short context that
situates the section within the page. The prompt is Anthropic's, word for word,
unless ``prompts.generate-section-context`` of the manifest replaces it. The
contexts are stored in the sidematter file next to the page
(``page.md.sidematter.yaml``), or with ``write_to="frontmatter"`` in the page's
own front matter, under the reserved ``sections`` mapping keyed by
``section_path``::

    sections:
      setup/retries:
        context: The retry settings of the Cedar deployment runbook ...

The Markdown chunker merges each entry into that section's chunks, so the
context is indexed like any other attribute, with ``prefix.fields`` or
``suffix.fields`` of the manifest, such as ``context: $.context``. No model runs
at chunking or indexing time. The page is sent once as a cached prompt prefix
and then read from the cache for its other sections. Answers are cached on disk
by content and prompt, so a re-run costs nothing and an edited page costs one
page.

A PDF file is read through ``PdfChunker``, text layer or local OCR, and gets one
context per page under ``pages.<n>.context`` of its sidematter file,
keyed by the 1-based page number. A PDF has no front matter, so its contexts go
to the sidematter even with ``write_to="frontmatter"``. Its ``crc`` is the CRC32
of the file bytes. The PDF itself is never modified.

Every run that writes also refreshes, with no model call, the ``breadcrumbs``
and ``notes`` of every section of every Markdown page in its sidematter (see
:mod:`duckdb_vectors.annotation.sections`), the concept subjects of every
section and PDF page when a SKOS scheme is in use (see
:mod:`duckdb_vectors.annotation.skos`), and the topics of every section and PDF
page when a topic vocabulary is in use (see
:mod:`duckdb_vectors.annotation.topics`).

A context written by an earlier version under ``retrieval.context`` (or
``llm.context``) is moved to ``context`` by any run that writes, with no model
call.

The commands rewrite the ``sections``, ``pages`` and ``crc`` keys of the file
they write to and nothing else; they never commit.
"""

import gzip
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from duckdb_vectors.annotation.documents import (
    CRC_KEY,
    LEGACY_NAMESPACE,
    NAMESPACE,
    document_crc,
    documents,
    is_current,
    is_pdf,
    markdown_chunker,
    page_crc,
    pdf_is_current,
    pdf_page_texts,
    read_front_matter,
    read_target,
    set_crc,
    set_front_matter_key,
    split_front_matter,
    target_for,
    write_sidematter,
)
from duckdb_vectors.annotation.sections import apply_attributes, stale_attributes
from duckdb_vectors.annotation.skos import apply_subjects, stale_subjects
from duckdb_vectors.annotation.topics import TopicList, apply_topics, stale_topics
from duckdb_vectors.batch.queue import Deferred
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.sidematter import page_entries, resolve_sections
from duckdb_vectors.evaluation.support import write_json
from duckdb_vectors.generation import AnswerCache, Model, Prompt
from duckdb_vectors.generation.prompts import prompt_for
from duckdb_vectors.indexing import WalkRules
from duckdb_vectors.skos import Scheme

# Key of the context prompt in the ``prompts`` section of the manifest.
PROMPT_KEY = "generate-section-context"
# Key of the context in a ``sections`` or ``pages`` entry, as ``$.context``.
FIELD = "context"
LEGACY_KEYS = (NAMESPACE, LEGACY_NAMESPACE)


def blocks_for(document: str, section: str, prompt: Prompt | None = None) -> list[dict]:
    """The user message: the page (a cacheable prefix), then the section.

    The prompt is cut after the paragraph that holds ``{document}``, so any
    prompt that places the page first sends it as a cached prefix. A prompt
    with nothing after that paragraph is sent as one block.
    """
    prompt = prompt or prompt_for(PROMPT_KEY, None)
    values = {"document": document, "chunk": section}
    start = prompt.user.index("{document}")
    end = prompt.user.find("\n\n", start)
    if end < 0:
        return [{"text": prompt.render(**values)}]
    head = prompt.model_copy(update={"user": prompt.user[:end]})
    tail = prompt.model_copy(update={"user": prompt.user[end:].lstrip("\n")})
    return [
        {"text": head.render(**values).rstrip()},
        {"cachePoint": {"type": "default"}},
        {"text": tail.render(**values)},
    ]


def entry_context(entry: Any) -> str | None:
    """The context of a ``sections`` or ``pages`` entry, at its new or legacy key."""
    if not isinstance(entry, dict):
        return None
    if entry.get(FIELD):
        return str(entry[FIELD])
    for key in LEGACY_KEYS:
        block = entry.get(key)
        if isinstance(block, dict) and block.get(FIELD):
            return str(block[FIELD])
    return None


def without_legacy(entry: dict) -> dict:
    """``entry`` without a context under a legacy key, and that key once empty."""
    entry = dict(entry)
    for key in LEGACY_KEYS:
        if not isinstance(entry.get(key), dict):
            continue
        block = dict(entry[key])
        block.pop(FIELD, None)
        if block:
            entry[key] = block
        else:
            entry.pop(key)
    return entry


def has_legacy(entries: Any) -> bool:
    """Whether one of ``entries`` holds a context under a legacy key."""
    if not isinstance(entries, dict):
        return False
    return any(
        isinstance(entry, dict) and without_legacy(entry) != entry
        for entry in entries.values()
    )


def migrated(entries: dict) -> dict:
    """``entries`` with every legacy context moved to ``context``."""
    result = {}
    for path, entry in entries.items():
        if isinstance(entry, dict):
            context = entry_context(entry)
            entry = without_legacy(entry)
            if context and not entry.get(FIELD):
                entry[FIELD] = context
        result[path] = entry
    return result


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
    prompt: Prompt | None = None,
) -> dict[str, str]:
    """The context of every unit (a section, or a PDF page), cached by content.

    ``units`` maps a key to its text, in document order. The whole document is
    ``document``, or the units joined when it is not given; with
    ``max_document_chars``, a longer one is replaced, for each
    unit, by its opening and the unit's neighbourhood (see :func:`window`).
    ``prompt`` replaces the packaged prompt.
    """
    prompt = prompt or prompt_for(PROMPT_KEY, None)
    full = document if document is not None else "\n\n".join(units.values()).strip()
    ordered = list(units.values())
    result: dict[str, str] = {}
    for index, (key_name, unit) in enumerate(units.items()):
        document = full
        if max_document_chars and len(full) > max_document_chars:
            document = window(full, ordered, index, max_document_chars)
        key = cache.key(*prompt.cache_parts(), model.model_id, document, unit)
        answer = cache.get(key)
        if answer is None:
            try:
                text = model(prompt.system, blocks_for(document, unit, prompt), 300)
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
    prompt: Prompt | None = None,
) -> dict[str, str]:
    """The context of every section of one page, cached by content.

    With ``max_document_chars``, a longer page is replaced, for each section,
    by its opening and the section's neighbourhood (see :func:`window`).
    """
    _, body = split_front_matter(text)
    sections = page_sections(chunker, text)
    return contexts_for_units(
        sections, model, cache, max_document_chars, body.strip(), prompt
    )


def contexts_for_pdf(
    path: Path,
    model: Model,
    cache: AnswerCache,
    max_document_chars: int | None = None,
    chunking: dict | None = None,
    prompt: Prompt | None = None,
) -> dict[str, str]:
    """The context of every page of a PDF, keyed by its 1-based page number.

    The model reads the text of the whole document, page order kept, and the
    page to situate. A page with no text gets no context.
    """
    texts = {
        str(number): text.strip()
        for number, text in pdf_page_texts(path, chunking).items()
        if text.strip()
    }
    return contexts_for_units(texts, model, cache, max_document_chars, None, prompt)


def merge_sections(
    front: dict, contexts: dict[str, str], key: str = "sections"
) -> dict:
    """The ``sections`` mapping with a ``context`` per section.

    ``key`` is ``pages`` for a PDF, whose entries are keyed by page number.

    Other keys of existing entries are kept; contexts of sections that no
    longer exist are dropped. A context left under a legacy key
    (``retrieval`` or ``llm``) is removed, and so is that key once empty.
    """
    existing = front.get(key)
    merged: dict = {}
    if isinstance(existing, dict):
        for path, entry in existing.items():
            if not isinstance(entry, dict):
                continue
            entry = without_legacy(entry)
            entry.pop(FIELD, None)
            if entry:
                merged[str(path)] = entry
    for path, context in contexts.items():
        merged[path] = {**merged.get(path, {}), FIELD: context}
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
    exclude: tuple[Path, ...] = (),
    chunking: dict | None = None,
    prompt: Prompt | None = None,
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> dict[str, dict[str, str]]:
    """``{document: {section_path or page: context}}`` for the folder.

    The documents are Markdown pages and PDF files. One whose ``crc`` matches
    its text (the file bytes for a PDF) and that already has all its contexts is
    left out, unless ``force``: it was tagged for this text already. The ``crc``
    and the contexts are read from ``target``, the file the contexts are written
    to; a PDF always uses its sidematter. ``chunking`` holds the options of the
    Markdown chunker, as the manifest's ``chunking`` section gives them, so that
    contexts are written for the sections that the index has.
    """
    files = documents(folder, exclude, rules, recursive)

    def one(path: Path) -> dict[str, str] | None:
        if is_pdf(path):
            if not force and pdf_is_up_to_date(path):
                return None
            return contexts_for_pdf(
                path, model, cache, max_document_chars, chunking, prompt
            )
        text = path.read_text(encoding="utf-8")
        chunker = markdown_chunker(chunking)
        try:
            if not force and page_is_current(path, text, chunker, target):
                return None
            return contexts_for_page(
                text, chunker, model, cache, max_document_chars, prompt
            )
        finally:
            chunker.end_indexing()

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(one, files))
    return {
        path.relative_to(folder).as_posix(): contexts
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
        entry_context(entry)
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
    return all(
        entry_context(sections.get(path)) for path in page_sections(chunker, text)
    )


def stale_pages(
    folder: Path,
    target: str = "sidematter",
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> list[str]:
    """Documents whose ``crc`` in ``target`` is missing or differs from the text."""
    stale = []
    for path in documents(folder, exclude, rules, recursive):
        stored = read_target(path, target_for(path, target)).get(CRC_KEY)
        stored = "" if stored is None else str(stored)
        if is_pdf(path):
            current = pdf_is_current(path, True, stored)
        else:
            current = is_current(path.read_text(encoding="utf-8"), True, stored)
        if not current:
            stale.append(path.relative_to(folder).as_posix())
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
            values: dict[str, Any] = {"pages": merged or None}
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


def migrate_contexts(
    folder: Path,
    target: str = "sidematter",
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> int:
    """Move every legacy context of ``folder`` to ``context``, with no model call.

    The contexts are read from ``target``, the sidematter for a PDF. Returns
    the files changed.
    """
    changed = 0
    for path in legacy_documents(folder, target, exclude, rules, recursive):
        if target_for(path, target) == "sidematter":
            key = "pages" if is_pdf(path) else "sections"
            entries = read_target(path, "sidematter")[key]
            changed += write_sidematter(path, {key: migrated(entries)})
            continue
        text = path.read_text(encoding="utf-8")
        sections = migrated(read_front_matter(text)["sections"])
        path.write_text(set_front_matter_key(text, "sections", sections), "utf-8")
        changed += 1
    return changed


def legacy_documents(
    folder: Path,
    target: str = "sidematter",
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> list[Path]:
    """The documents of ``folder`` that hold a context under a legacy key."""
    found = []
    for path in documents(folder, exclude, rules, recursive):
        key = "pages" if is_pdf(path) else "sections"
        if has_legacy(read_target(path, target_for(path, target)).get(key)):
            found.append(path)
    return found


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
    chunking: dict | None = None,
    exclude: tuple[Path, ...] = (),
    scheme: Scheme | None = None,
    topics: TopicList | None = None,
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> int:
    """Write the contexts of a pack into the pages, with no model call.

    Every page, section and PDF page of the pack has to exist in ``folder``, else
    nothing is written: a pack applied to other pages would index stale contexts.
    A section key that differs from the chunker's path only in punctuation, such
    as ``clipboard-rs`` for ``clipboard.rs``, is written under the chunker's path.
    """
    pack = load_pack(pack_path)
    contexts: dict[str, dict[str, str]] = {}
    chunker = markdown_chunker(chunking)
    missing = []
    for name, page_contexts in pack["contexts"].items():
        path = folder / name
        if not path.is_file():
            missing.append(name)
            continue
        if is_pdf(path):
            known = {str(n) for n in range(1, pdf_page_count(path) + 1)}
            missing += [f"{name}#{s}" for s in page_contexts if str(s) not in known]
            contexts[name] = page_contexts
            continue
        sections = page_sections(chunker, path.read_text(encoding="utf-8"))
        wrapped = {key: {"context": text} for key, text in page_contexts.items()}
        resolved, unknown = resolve_sections(wrapped, sections)
        missing += [f"{name}#{s}" for s in unknown]
        contexts[name] = {key: entry["context"] for key, entry in resolved.items()}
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
        report.update(
            apply_derived(
                folder, chunking, exclude, scheme, topics, target, rules, recursive
            )
        )
    write_json(work / "context-report.json", report)
    print(report, file=sys.stderr)
    return 0


def apply_derived(
    folder: Path,
    chunking: dict | None = None,
    exclude: tuple[Path, ...] = (),
    scheme: Scheme | None = None,
    topics: TopicList | None = None,
    target: str = "sidematter",
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> dict:
    """Write the annotations that need no model; returns the pages changed.

    Legacy contexts in ``target`` move to ``context``. Then the breadcrumbs and
    notes of every section, its concept subjects when there is a scheme, and its
    topics when there is a topic list.
    """
    report = {
        "contexts_migrated": migrate_contexts(
            folder, target, exclude, rules, recursive
        ),
        "attributes_changed": apply_attributes(
            folder, chunking, exclude, rules, recursive
        ),
    }
    if scheme is not None:
        report["subjects_changed"] = apply_subjects(
            folder, scheme, chunking, exclude, rules, recursive
        )
    if topics is not None:
        report["topics_changed"] = apply_topics(
            folder, topics, chunking, exclude, rules, recursive
        )
    return report


def stale_derived(
    folder: Path,
    chunking: dict | None = None,
    exclude: tuple[Path, ...] = (),
    scheme: Scheme | None = None,
    topics: TopicList | None = None,
    target: str = "sidematter",
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> list[str]:
    """The pages whose model-free annotations are out of date.

    A page with a context under a legacy key in ``target`` is out of date.
    """
    stale = set(stale_attributes(folder, chunking, exclude, rules, recursive))
    stale |= {
        path.relative_to(folder).as_posix()
        for path in legacy_documents(folder, target, exclude, rules, recursive)
    }
    if scheme is not None:
        stale |= set(
            stale_subjects(folder, scheme, chunking, exclude, rules, recursive)
        )
    if topics is not None:
        stale |= set(stale_topics(folder, topics, chunking, exclude, rules, recursive))
    return sorted(stale)


def annotate_derived(
    folder: Path,
    work: Path,
    chunking: dict | None = None,
    exclude: tuple[Path, ...] = (),
    scheme: Scheme | None = None,
    topics: TopicList | None = None,
    dry_run: bool = False,
    target: str = "sidematter",
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> dict:
    """Refresh only the annotations that need no model; returns a report.

    No section context is written or removed. With ``dry_run``, nothing is
    written and the report lists the pages that a run would change.
    """
    report: dict = {"model": None, "contexts": "skipped"}
    if dry_run:
        report["would_change"] = stale_derived(
            folder, chunking, exclude, scheme, topics, target, rules, recursive
        )
    else:
        report.update(
            apply_derived(
                folder, chunking, exclude, scheme, topics, target, rules, recursive
            )
        )
        write_json(work / "context-report.json", report)
    return report


def annotate(
    folder: Path,
    work: Path,
    model: Model,
    workers: int = 8,
    max_document_chars: int | None = None,
    force: bool = False,
    write_to: str = "sidematter",
    dry_run: bool = False,
    exclude: tuple[Path, ...] = (),
    chunking: dict | None = None,
    scheme: Scheme | None = None,
    topics: TopicList | None = None,
    prompt: Prompt | None = None,
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> dict:
    """Write the contexts of every document of ``folder``; returns a report.

    The contexts go to ``work/contexts.json`` and, unless ``dry_run``, into the
    pages. ``prompt`` replaces the packaged prompt. With a batch queue on
    ``model``, a document whose requests are still deferred makes the run
    incomplete, and :class:`Deferred` is raised before anything is written into
    the pages.
    """
    cache = AnswerCache(work / "cache" / "context", model.usage)
    contexts = contextualize_folder(
        folder,
        model,
        cache,
        workers,
        max_document_chars,
        force,
        write_to,
        exclude,
        chunking,
        prompt,
        rules,
        recursive,
    )
    if model.batch is not None and model.batch.deferred:
        raise Deferred("annotate")
    sizes = sorted(
        len(text.split()) for page in contexts.values() for text in page.values()
    )
    report: dict = {
        "prompt": (prompt or prompt_for(PROMPT_KEY, None)).label,
        "model": model.spec,
        "pages": len(contexts),
        "sections": len(sizes),
        "median_words": sizes[len(sizes) // 2] if sizes else 0,
        "max_document_chars": max_document_chars,
        "usage": model.report(),
    }
    write_json(work / "contexts.json", {**report, "contexts": contexts})
    if not dry_run:
        report["pages_changed"] = apply_contexts(folder, contexts, target=write_to)
        report.update(
            apply_derived(
                folder, chunking, exclude, scheme, topics, write_to, rules, recursive
            )
        )
    write_json(work / "context-report.json", report)
    return report
