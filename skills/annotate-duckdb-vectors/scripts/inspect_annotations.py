"""Check the annotations of a knowledge base before it is indexed or measured.

Reads the manifest, chunks every Markdown page as ``index`` would, and reports:

- the coverage of each annotation: context, breadcrumbs, notes, topics and SKOS
  subjects, as a share of the sections;
- the pages where some sections have a context and others do not;
- the contexts written identically for several sections;
- the pages whose ``crc`` or derived attributes are stale;
- the sections whose front matter and sidematter set the same key differently;
- the longest projected text, in estimated tokens, against the window of the
  embedding model.

    python inspect_annotations.py [MANIFEST_OR_FOLDER]

Exit 0 when clean, 1 on a problem (stale page, collision, text past the window),
2 when the manifest cannot be read. Missing and duplicate contexts are warnings.
"""

import argparse
import io
import sys
from collections import Counter, defaultdict
from pathlib import Path

from duckdb_vectors.annotation.annotate import stale_pages
from duckdb_vectors.annotation.documents import pages, read_front_matter
from duckdb_vectors.annotation.sections import stale_attributes
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.sidematter import read_sidematter
from duckdb_vectors.manifest import ManifestError, load_manifest
from duckdb_vectors.tag_stats import input_window
from duckdb_vectors.tagging import parse_tag_field, project_placed, projected_text

CHARS_PER_TOKEN = 4
ANNOTATIONS = {
    "context": lambda m: (m.get("retrieval") or {}).get("context"),
    "breadcrumbs": lambda m: m.get("breadcrumbs"),
    "notes": lambda m: m.get("notes"),
    "topics": lambda m: m.get("topics"),
    "skos": lambda m: (m.get("skos") or {}).get("subject"),
}


def collisions(path: Path) -> list[str]:
    """Section keys that the front matter and the sidematter set differently."""
    native = read_front_matter(path.read_text(encoding="utf-8")).get("sections")
    side = read_sidematter(path).get("sections")
    if not isinstance(native, dict) or not isinstance(side, dict):
        return []
    found = []
    for section, entry in side.items():
        theirs = native.get(section)
        if not isinstance(entry, dict) or not isinstance(theirs, dict):
            continue
        for key in sorted(set(entry) & set(theirs)):
            if entry[key] != theirs[key]:
                found.append(f"{section}: {key}")
    return found


def main(argv: list[str] | None = None) -> int:
    # UTF-8 on a pipe of any code page, such as cp1252 on Windows (#111)
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "manifest", nargs="?", default=".", help="Manifest, or its folder."
    )
    args = parser.parse_args(argv)
    try:
        manifest = load_manifest(args.manifest)
    except ManifestError as error:
        print(error, file=sys.stderr)
        return 2
    folder = Path(manifest.pages)
    # The files of `index`: the section `indexing` of the manifest applies.
    walk = {"rules": manifest.walk_rules(), "recursive": manifest.recursive}
    chunker = MarkdownChunker(**manifest.chunking.options())
    prefix = [parse_tag_field(spec) for spec in manifest.prefix.fields]
    suffix = [parse_tag_field(spec) for spec in manifest.suffix.fields]
    window = input_window(manifest.embeddings.model)

    sections: dict[str, dict] = {}
    longest = (0, "")
    for path in pages(folder, **walk):
        chunks = list(chunker.chunk_file(path))
        if not chunks:
            continue
        before, after = project_placed([c.metadata for c in chunks], prefix, suffix)
        for chunk, head, tail in zip(chunks, before, after, strict=True):
            page = path.relative_to(folder).as_posix()
            name = f"{page}#{chunk.metadata.get('section_path')}"
            sections.setdefault(name, chunk.metadata)
            tokens = len(projected_text(chunk.text, head, tail)) // CHARS_PER_TOKEN
            if tokens > longest[0]:
                longest = (tokens, name)

    problems = 0
    total = len(sections) or 1
    print(f"# Annotations of {folder}\n")
    print(
        f"{len(sections)} sections; prefix {manifest.prefix.fields or 'none'}; "
        f"suffix {manifest.suffix.fields or 'none'}\n"
    )
    print("| Annotation | Sections | Coverage |\n| --- | --- | --- |")
    for label, read in ANNOTATIONS.items():
        count = sum(1 for meta in sections.values() if read(meta))
        print(f"| {label} | {count} | {count / total:.0%} |")

    by_page: dict[str, list[bool]] = defaultdict(list)
    contexts: Counter[str] = Counter()
    for name, meta in sections.items():
        context = ANNOTATIONS["context"](meta)
        by_page[name.split("#")[0]].append(bool(context))
        if context:
            contexts[str(context).strip()] += 1
    partial = sorted(page for page, has in by_page.items() if any(has) and not all(has))
    duplicates = [text for text, count in contexts.items() if count > 1]
    print("\n## Warnings\n")
    for page in partial:
        print(f"- {page}: some sections have no context")
    for text in duplicates:
        print(f"- the same context is written {contexts[text]} times: {text[:60]}…")
    if not partial and not duplicates:
        print("- none")

    if window is None:
        print(f"\nLongest text ≈ {longest[0]} tokens; no known window for the model.")
    else:
        print(f"\nLongest text ≈ {longest[0]} of {window} tokens.")
    print("\n## Problems\n")
    stale = sorted(set(stale_attributes(folder, manifest.chunking.options(), **walk)))
    if contexts:
        stale = sorted(set(stale) | set(stale_pages(folder, **walk)))
    for page in stale:
        print(f"- {page}: stale; run `duckdb-vectors annotate`")
    clashes = [(p, c) for p in pages(folder, **walk) for c in collisions(p)]
    for path, clash in clashes:
        where = path.relative_to(folder).as_posix()
        print(f"- {where}: front matter and sidematter differ on {clash}")
    problems += len(stale) + len(clashes)
    if window is not None and longest[0] > window:
        print(
            f"- {longest[1]}: ≈ {longest[0]} tokens, past the window of {window}; "
            "shorten the prefix"
        )
        problems += 1
    if not problems:
        print("- none")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
