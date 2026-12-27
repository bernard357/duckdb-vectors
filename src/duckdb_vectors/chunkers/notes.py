"""The notes of the memory: one note gives one chunk.

The Markdown chunker cuts a page at its headings, and a note is one idea. A file
of the memory folder that is not a note is refused, with its reasons.
"""

import logging
from collections.abc import Iterator
from pathlib import Path

from duckdb_vectors.chunkers.filesystem import DOCUMENT_KEY, FilesystemChunker, reserve
from duckdb_vectors.indexing import RefusedFileError, SkipReason
from duckdb_vectors.models import Chunk
from duckdb_vectors.notes import InvalidNoteError, read_note

logger = logging.getLogger(__name__)


class NoteChunker(FilesystemChunker):
    """Read the Markdown files of the memory ``folder``, and no other file."""

    mimetypes = frozenset({"text/markdown"})
    parallel_safe = True

    def __init__(self, folder: Path) -> None:
        self._folder = Path(folder).resolve()
        # Whether a folder is in the memory: files share it.
        self._inside: dict[Path, bool] = {}
        self._ids: dict[str, Path] = {}

    def begin_indexing(self) -> None:
        self._ids = {}

    def handles(self, path: Path) -> bool:
        """Claim the Markdown files of the memory folder and of its sub-folders."""
        if not super().handles(path):
            return False
        inside = self._inside.get(path.parent)
        if inside is None:
            inside = path.parent.resolve().is_relative_to(self._folder)
            self._inside[path.parent] = inside
        return inside

    def chunk_file(self, path: Path) -> Iterator[Chunk]:
        """The chunk of the note at ``path``.

        Raises:
            RefusedFileError: the file is not a note.
        """
        try:
            read = read_note(path)
        except InvalidNoteError as error:
            raise RefusedFileError(SkipReason.INVALID_NOTE, str(error)) from error
        for warning in read.warnings:
            logger.warning("%s: %s", path, warning)
        first = self._ids.setdefault(read.note.id, path)
        if first != path:
            logger.warning(
                "the id %s is in two files, %s and %s: give another one to the copy",
                read.note.id,
                first,
                path,
            )
        reserve(read.metadata, DOCUMENT_KEY, {"title": read.note.title})
        yield Chunk(
            chunk_id=f"{path}:0",
            text=read.note.text,
            locator=str(path),
            title=read.note.title,
            metadata=read.metadata,
        )
