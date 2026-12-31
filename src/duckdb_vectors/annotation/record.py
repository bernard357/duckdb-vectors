"""What ``annotate`` read last, so that ``status`` knows what changed since.

Reading every page again to compare its annotations is exact, and slow on a
large folder. This record, ``annotated.json`` in the work folder, has the state
of each page and a digest of the vocabulary, so the comparison reads only the
pages whose size or date changed.
"""

import datetime
import json
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, ValidationError

from duckdb_vectors.annotation.documents import documents
from duckdb_vectors.freshness import Changes, Record, differences, stamp_of
from duckdb_vectors.indexing import WalkRules

if TYPE_CHECKING:
    from duckdb_vectors.vocabulary import Vocabulary

RECORD_NAME = "annotated.json"


class Annotated(BaseModel):
    """The pages of the last ``annotate``, and the vocabulary that it used."""

    record: Record
    vocabulary: str


def vocabulary_digest(vocabulary: "Vocabulary | None") -> str:
    """A digest of the vocabulary: another one gives other labels."""
    parts = (vocabulary.topics, vocabulary.scheme) if vocabulary else (None, None)
    text = json.dumps(
        [
            part.model_dump(mode="json", exclude={"path"}) if part else None
            for part in parts
        ],
        sort_keys=True,
        default=str,
    )
    return sha256(text.encode()).hexdigest()


def write_annotated(
    folder: Path,
    work: Path,
    vocabulary: "Vocabulary | None",
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> None:
    """Keep the state of the pages, once they are annotated."""
    now = datetime.datetime.now(datetime.UTC).isoformat()
    found = Annotated(
        record=Record(
            folder=str(folder.resolve()),
            recursive=recursive,
            indexed_at=now,
            changed_at=now,
            files={
                path.relative_to(folder).as_posix(): stamp_of(path)
                for path in documents(folder, exclude, rules, recursive)
            },
        ),
        vocabulary=vocabulary_digest(vocabulary),
    )
    work.mkdir(parents=True, exist_ok=True)
    (work / RECORD_NAME).write_text(found.model_dump_json(), encoding="utf-8")


def read_annotated(
    folder: Path,
    work: Path,
    vocabulary: "Vocabulary | None",
    exclude: tuple[Path, ...] = (),
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> Changes | None:
    """The pages that changed since their annotation, or ``None`` before one.

    ``reason`` tells that the vocabulary changed.
    """
    path = work / RECORD_NAME
    if not path.is_file():
        return None
    try:
        before = Annotated.model_validate_json(path.read_text(encoding="utf-8"))
    except (ValidationError, UnicodeDecodeError):
        return None
    changes = differences(
        before.record,
        {
            item.relative_to(folder).as_posix(): item
            for item in documents(folder, exclude, rules, recursive)
        },
    )
    if before.vocabulary != vocabulary_digest(vocabulary):
        changes.reason = "the vocabulary changed after the last annotation"
    return changes
