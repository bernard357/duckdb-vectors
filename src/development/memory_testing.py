"""What the tests of the memory share: notes as files, and a knowledge base."""

import datetime
from pathlib import Path
from typing import Any

from duckdb_vectors.chunkers.sidematter import sidematter_path
from duckdb_vectors.manifest import MANIFEST_NAME, Manifest, load_manifest
from duckdb_vectors.notes import NewNote, Note, note_text, with_attributes

CREATED = datetime.datetime(2026, 12, 27, 14, 12, tzinfo=datetime.UTC)


def new_note(**changes: Any) -> NewNote:
    """A note that follows the rules, with some values changed."""
    values = {
        "text": "Refunds take 30 days for consumers.",
        "title": "Refund delay",
        "kind": "semantic",
        "keywords": ["refund", "delay", "consumer"],
        "tags": ["billing"],
        "context": "Delay of refunds, from the policy of 2026.",
    }
    return NewNote(**{**values, **changes})


def stored(note: NewNote, **changes: Any) -> Note:
    """``note`` as the memory would keep it."""
    values = {
        "id": "20261227-refund-delay",
        "created": CREATED,
        "status": "active",
        "revision": 1,
        "updated": CREATED,
        "updated_by": "agent",
    }
    return Note(**{**note.model_dump(), **values, **changes})


def write_note(folder: Path, note: Note, name: str | None = None) -> Path:
    """Write both files of ``note``, as a person or a git checkout would."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (name or f"{note.id}.md")
    path.write_bytes(note_text(note).encode())
    sidematter_path(path).write_bytes(with_attributes("", note).encode())
    return path


def memory_base(root: Path, write: bool = True, extra: str = "") -> Manifest:
    """A knowledge base with two documents and an empty memory."""
    pages = root / "pages"
    pages.mkdir(parents=True, exist_ok=True)
    (pages / "policy.md").write_text("# Policy\n\nThe policy of refunds.\n")
    (pages / "backup.md").write_text("# Backups\n\nBackups run at night.\n")
    (root / MANIFEST_NAME).write_text(
        "pages: pages\nembeddings: hashing\n"
        f"memory:\n  write: {str(write).lower()}\n{extra}"
    )
    return load_manifest(root)
