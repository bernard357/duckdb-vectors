"""Migrate a single-document questions file to the multi-document format.

The old ``.questions-and-answers.yaml`` was one YAML document with an envelope
(``version``, ``corpus``, ``licence``, ``provenance``, ``strata``, split rule)
and a ``questions`` list. This one-off script keeps each question's id, split,
pages and quotes, maps its single grade to one grading channel, computes the
hash, drops the envelope and writes one document per question. A question marked
``valid: false`` is written commented out, so it stays set aside.

    $ uv run python -m scripts.migrate_questions_and_answers --file FILE

Exit status: 0 written, 1 already migrated and kept, 2 a source that cannot be
converted.
"""

import argparse
import json
import sys
from pathlib import Path

import yaml

from duckdb_vectors.evaluation.reference import (
    Evidence,
    ReferenceQuestion,
    ReferenceSet,
    content_hash,
)

CHANNELS = ("agent", "human")


class ConversionError(ValueError):
    """The source cannot be converted."""


def documents(text: str) -> list:
    return [document for document in yaml.safe_load_all(text) if document is not None]


def convert(
    data: dict, channel: str
) -> tuple[ReferenceSet, list[ReferenceQuestion], dict]:
    """The migrated set, the questions set aside, and the counts."""
    if channel not in CHANNELS:
        raise ConversionError(f"unknown channel {channel!r}: agent or human")
    questions = data.get("questions")
    if not isinstance(questions, list):
        raise ConversionError("already multi-document or not a reference set")
    legacy = [
        evidence
        for question in questions
        if isinstance(question, dict)
        for evidence in question.get("evidence") or []
        if isinstance(evidence, dict)
    ]
    if data.get("version") == 1 or any(item.get("chunk") for item in legacy):
        raise ConversionError("version 1 reference set: only quoted evidence is read")
    kept: list[ReferenceQuestion] = []
    aside: list[ReferenceQuestion] = []
    for item in questions:
        if not isinstance(item, dict) or not str(item.get("question", "")).strip():
            continue
        evidence = [
            Evidence(
                page=str(entry.get("page") or ""),
                quote=str(entry["quote"]),
                grades={channel: int(entry.get("grade", 0))},
            )
            for entry in item.get("evidence") or []
            if isinstance(entry, dict) and str(entry.get("quote", "")).strip()
        ]
        question = ReferenceQuestion(
            id=str(item.get("id") or ""),
            question=str(item["question"]),
            answer=str(item.get("answer") or ""),
            split=str(item.get("split") or ""),
            evidence=evidence,
        )
        question.hash = content_hash(question.question, question.quotes)
        (aside if item.get("valid") is False else kept).append(question)
    counts = {"questions": len(kept), "set_aside": len(aside), "channel": channel}
    return ReferenceSet(questions=kept).check(), aside, counts


def _document(question: ReferenceQuestion) -> str:
    data = question.model_dump()
    for key in ("id", "hash", "answer", "split"):
        if not data[key]:
            del data[key]
    for evidence in data["evidence"]:
        if not evidence["page"]:
            del evidence["page"]
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=88)


def render(
    reference: ReferenceSet, aside: list[ReferenceQuestion], channel: str
) -> str:
    documents = [_document(question) for question in reference.questions]
    for question in aside:
        text = _document(question)
        documents.append(
            "\n".join(f"# {line}" if line else "#" for line in text.splitlines()) + "\n"
        )
    header = f"# Migrated questions; legacy grades mapped to {channel}.\n"
    return header + "\n---\n".join(doc.rstrip("\n") for doc in documents) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--channel", choices=CHANNELS, default="agent")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    path: Path = args.file
    if not path.is_file():
        print(f"error: {path}: not a file", file=sys.stderr)
        return 2
    try:
        found = documents(path.read_text(encoding="utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        print(f"error: {path}: not readable as YAML: {error}", file=sys.stderr)
        return 2
    already = (
        len(found) != 1 or not isinstance(found[0], dict) or "questions" not in found[0]
    )
    if already:
        print(f"{path} is already multi-document; nothing written", file=sys.stderr)
        return 1
    try:
        reference, aside, counts = convert(found[0], args.channel)
    except ConversionError as error:
        print(f"error: {path}: {error}", file=sys.stderr)
        return 2
    text = render(reference, aside, args.channel)
    if not args.dry_run:
        path.write_text(text, encoding="utf-8")
    print(
        json.dumps(
            {
                "file": str(path),
                **counts,
                "digest": reference.digest(),
                "dry_run": args.dry_run,
            },
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
