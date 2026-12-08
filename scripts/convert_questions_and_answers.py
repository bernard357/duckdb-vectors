"""Convert questions judged by chunk id into ``.questions-and-answers.yaml``.

A one-off migration (issue #117). The source is a version 1 reference set, or a
work folder with a judged and split ``validation.json``; its evidence names
chunk ids of one chunking. The script cuts the pages of ``--manifest`` with the
chunking of that manifest, finds every golden chunk, and keeps from it the run
of one or two sentences that shares the most words with the reference answer:
the quote. The result is a version 2 reference set, whose quotes score any
chunking of the same pages. No model is called, and two runs write the same
bytes.

    $ .venv/bin/python -m scripts.convert_questions_and_answers \\
        --manifest kb/.duckdb-vectors.yaml --from kb/reference-set.yaml

``--to`` writes elsewhere than ``<pages>/.questions-and-answers.yaml``; the
stale questions of the summary are then measured against the folder of
``--to``, so questions judged on an old copy of the pages can be checked against
the live ones. Grade-0 evidence is dropped. Exit status: 0 written, 1 an
existing file kept (use ``--force``), 2 a source that cannot be converted.
"""

import argparse
import json
import re
import sys
from pathlib import Path

from duckdb_vectors.evaluation.quotes import (
    FILE_NAME,
    matches,
    normalize,
    page_body,
    stale_questions,
)
from duckdb_vectors.evaluation.reference import (
    GOLDEN_GRADE,
    Evidence,
    ReferenceError,
    ReferenceSet,
    dump_reference_set,
    from_validation,
    load_reference_set,
)
from duckdb_vectors.evaluation.support import chunk_folder
from duckdb_vectors.evaluation.validation import load_set
from duckdb_vectors.manifest import ManifestError, load_manifest
from duckdb_vectors.models import Chunk

_END = re.compile(r"(?<=[.!?…])[ \t]+|\n+")
_WORD = re.compile(r"\w{3,}", re.UNICODE)


class ConversionError(ValueError):
    """The source cannot be converted; the message names the question."""


def sentences(text: str) -> list[tuple[int, int]]:
    """Spans of the sentences of ``text``: cut after ``.``, ``!``, ``?`` or ``…``
    followed by a space, and at every line break."""
    spans = []
    start = 0
    for match in _END.finditer(text):
        spans.append((start, match.start()))
        start = match.end()
    spans.append((start, len(text)))
    trimmed = []
    for a, b in spans:
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if a < b:
            trimmed.append((a, b))
    return trimmed


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.casefold()))


def best_quote(text: str, answer: str, page: str) -> tuple[str, bool]:
    """The quote of a graded chunk, and whether it is a fallback to review.

    Runs of one or two consecutive sentences are ranked by the number of words
    of three letters or more they share with ``answer``; on a tie one sentence
    wins over two, then the earliest. A run that is not in ``page`` is skipped.
    With no shared word, the first two sentences are kept.
    """
    spans = sentences(text)
    body = normalize(page)
    wanted = _words(answer)
    runs = []
    for index, (start, end) in enumerate(spans):
        runs.append((start, end, 1, index))
        if index + 1 < len(spans):
            runs.append((start, spans[index + 1][1], 2, index))
    ranked = sorted(
        runs,
        key=lambda run: (-len(_words(text[run[0] : run[1]]) & wanted), run[2], run[3]),
    )
    present = [run for run in ranked if normalize(text[run[0] : run[1]]) in body]
    if present and _words(text[present[0][0] : present[0][1]]) & wanted:
        start, end, _, _ = present[0]
        return text[start:end], False
    in_order = sorted(present, key=lambda run: (run[3], -run[2]))
    if in_order:
        start, end, _, _ = in_order[0]
        return text[start:end], True
    return text.strip(), True


def read_source(source: Path, licence: str | None) -> ReferenceSet:
    """The version 1 reference set of a file or of a work folder."""
    if source.is_dir():
        if not licence:
            raise ConversionError("a work folder needs --licence")
        return from_validation(load_set(source), licence=licence)
    reference = load_reference_set(source)
    if reference.version != 1:
        raise ConversionError(f"{source} is already version {reference.version}")
    return reference


def convert(
    reference: ReferenceSet, chunks: list[Chunk], pages: Path, provenance: dict
) -> tuple[ReferenceSet, dict]:
    """The version 2 set of ``reference`` and the counts of the conversion."""
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    bodies: dict[str, str] = {}
    fallback: list[str] = []
    inside = 0
    questions = []
    for question in reference.questions:
        if question.alternatives:
            raise ConversionError(
                f"question {question.id} has alternatives: not supported"
            )
        evidence = []
        for item in question.evidence:
            if item.grade < GOLDEN_GRADE:
                continue
            chunk = by_id.get(item.chunk)
            if chunk is None:
                raise ConversionError(
                    f"question {question.id}: chunk {item.chunk} is not in the "
                    "pages under this chunking"
                )
            if chunk.source not in bodies:
                bodies[chunk.source] = page_body(pages / chunk.source)
            quote, kept = best_quote(chunk.text, question.answer, bodies[chunk.source])
            if kept:
                fallback.append(question.id)
            inside += sum(
                1
                for other in chunks
                if other.source == chunk.source
                and len(normalize(other.text)) < len(normalize(quote))
                and matches(other.text, quote)
            )
            evidence.append(Evidence(page=chunk.source, quote=quote, grade=item.grade))
        questions.append(question.model_copy(update={"evidence": evidence}))
    converted = ReferenceSet(
        version=2,
        corpus=reference.corpus,
        licence=reference.licence,
        provenance=provenance,
        strata=reference.strata,
        split=reference.split,
        questions=questions,
    ).check()
    counts = {
        "questions": len(questions),
        "quotes": sum(len(q.evidence) for q in questions),
        "fallback": sorted(set(fallback)),
        "inside_matches": inside,
    }
    return converted, counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument(
        "--from",
        dest="source",
        type=Path,
        help="A version 1 reference set or a work folder (default: the work "
        "folder of the manifest).",
    )
    parser.add_argument(
        "--to", type=Path, help=f"Default: {FILE_NAME} at the root of the pages."
    )
    parser.add_argument("--licence", help="Required from a work folder.")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    try:
        manifest = load_manifest(args.manifest)
    except ManifestError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    pages = Path(manifest.pages)
    source = args.source or Path(manifest.work)
    target = args.to or pages / FILE_NAME
    if target.exists() and not args.force and not args.dry_run:
        print(
            f"{target} exists; nothing written. Replace it with --force",
            file=sys.stderr,
        )
        return 1
    chunker = manifest.chunking.spec()
    try:
        reference = read_source(source, args.licence)
        provenance = {
            **reference.provenance,
            "quoted_from": {
                "source": str(source),
                "digest": reference.digest(),
                "chunker": chunker,
            },
        }
        converted, counts = convert(
            reference, chunk_folder(pages, chunker), pages, provenance
        )
    except (ConversionError, ReferenceError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    stale = stale_questions(converted, target.parent)
    if not args.dry_run:
        dump_reference_set(converted, target)
        print(f"wrote {target}", file=sys.stderr)
    print(
        json.dumps(
            {
                "file": str(target),
                **counts,
                "stale": stale,
                "digest": converted.digest(),
                "dry_run": args.dry_run,
            },
            indent=1,
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
