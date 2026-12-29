"""Label documents with an approved vocabulary, from Python or through MCP.

:func:`update_vocabulary` and :func:`assign_labels` are the public surface. They
mirror the MCP tools of the same names: the same arguments, defaults and reasons
of errors, and ``model_dump()`` of an answer is what the tool returns. The tools
share :func:`extend` and :func:`label_targets`, which take a :class:`Place`.

Everything is written in files next to the documents, never in the database.
Writers of these files take turns with the lock of the memory of notes, whose
notes can be labelled too. A request is checked before the lock is asked, so a
refusal or a preview writes nothing, and nobody holds the lock while it waits
for the database.
"""

import contextlib
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

import duckdb
from pydantic import BaseModel, ValidationError

from duckdb_vectors.catalog import require_index
from duckdb_vectors.config import Settings
from duckdb_vectors.drafts import _Answer
from duckdb_vectors.edits import LabelError
from duckdb_vectors.embedders.base import embed_queries
from duckdb_vectors.indexer import MEMORY_LOCK
from duckdb_vectors.labels import (
    assign,
    parse_target,
    read_members,
    read_sections,
    without,
)
from duckdb_vectors.locks import LockBusyError, file_lock
from duckdb_vectors.store import VectorStore
from duckdb_vectors.strength import SHARE, Selection, is_cut, select
from duckdb_vectors.vocabulary import (
    MAX_CHANGES,
    Change,
    Vocabulary,
    extend_vocabulary,
    read_vocabulary,
    resolve_label,
    words_of,
)

MAX_TARGETS = 200
_NEXT = "call index: filters do not see this change yet"


class VocabularyUpdate(_Answer):
    """What was added to the vocabulary; ``text`` is for a dry run only."""

    written: bool
    files: list[str]
    entries: list[str]
    text: dict[str, str] | None = None


class SkippedTarget(_Answer):
    """A target that could not change, and why."""

    target: str
    reason: str


class LabelExample(_Answer):
    """A section that would get the label, with the start of its text."""

    target: str
    text: str


class LabelAssignment(_Answer):
    """The documents whose labels changed, or would change with a dry run.

    ``documents`` and ``skipped`` hold the first 50; ``changed`` and
    ``skipped_total`` count them all. ``left_out`` is for a group of sections.
    """

    label: str
    kind: Literal["topic", "concept"]
    written: bool
    changed: int
    documents: list[str]
    unchanged: int
    skipped: list[SkippedTarget]
    skipped_total: int
    left_out: int | None = None
    examples: list[LabelExample] | None = None
    next: str | None = None


class Place(BaseModel):
    """Where the documents, the vocabulary and the lock of the writers are."""

    folder: Path
    title: str
    vocabulary_folder: Path
    topics_scheme: str | None = None
    skos_scheme: str | None = None
    lock_path: Path
    lock_timeout: float

    @classmethod
    def of(
        cls, settings: Settings, folder: Path | None = None, title: str | None = None
    ) -> "Place":
        """The place of a knowledge base, whose documents are in ``folder``.

        Raises:
            LabelError: without a manifest, nothing tells where the documents are.
        """
        manifest = settings.manifest
        if manifest is None:
            raise LabelError(
                "this store has no manifest, which names the folder of the documents: "
                "open it with VectorStore(manifest=...)"
            )
        folder = folder or settings.pages
        return cls(
            folder=folder,
            title=title or manifest.title or folder.resolve().name,
            vocabulary_folder=manifest.vocabulary_folder,
            topics_scheme=settings.topics_scheme,
            skos_scheme=settings.skos_scheme,
            lock_path=settings.work / MEMORY_LOCK,
            lock_timeout=settings.lock_timeout,
        )

    def vocabulary(self) -> Vocabulary:
        """The vocabulary as its files are now."""
        return read_vocabulary(
            self.vocabulary_folder, self.topics_scheme, self.skos_scheme
        )

    @contextlib.contextmanager
    def writing(self) -> Iterator[None]:
        """Hold the lock of the writers.

        Raises:
            LabelError: another writer kept it, or its file cannot be created.
        """
        with contextlib.ExitStack() as held:
            try:
                held.enter_context(file_lock(self.lock_path, self.lock_timeout))
            except LockBusyError as error:
                raise LabelError(
                    f"another writer is at work, nothing is written: {error}"
                ) from error
            except OSError as error:
                raise LabelError(
                    f"nothing is written: cannot lock {self.lock_path}: "
                    f"{error.strerror or error}"
                ) from error
            yield


def extend(place: Place, changes: list[Change], dry_run: bool) -> VocabularyUpdate:
    """Apply every change to the vocabulary, or none.

    Raises:
        LabelError: with the reason of the refusal.
    """
    preview = extend_vocabulary(place.vocabulary(), changes, place.title, True)
    if dry_run:
        return VocabularyUpdate(**preview)
    with place.writing():
        # Another writer may have changed it since the preview.
        answer = extend_vocabulary(place.vocabulary(), changes, place.title)
    return VocabularyUpdate(**answer)


def label_targets(
    place: Place,
    opening: Callable[[], contextlib.AbstractContextManager[duckdb.DuckDBPyConnection]],
    embed: Callable[[str], Sequence[float]],
    label: str,
    group: str | None,
    targets: Sequence[str] | None,
    exclude: Sequence[str] | None,
    share: float | None,
    remove: bool,
    dry_run: bool,
) -> LabelAssignment:
    """Give ``label`` to targets, or take it away, in the sidematter files.

    ``opening`` gives a connection to read the index, and ``embed`` the vector of
    a query, which only a group of sections needs.

    Raises:
        LabelError: with the reason of the refusal.
        CatalogError: nothing was indexed.
    """
    if (group is None) == (targets is None):
        raise LabelError("give either `group` or `targets`")
    vocabulary = place.vocabulary()
    kind, name = resolve_label(vocabulary, label)
    selection: Selection | None = None
    with opening() as con:
        require_index(con)
        known = read_sections(con)
        if group is None:
            chosen = [parse_target(at, known) for at in targets or []]
        else:
            chosen = read_members(con, group)
        cut = group is not None and is_cut(con, group) and not remove
        if share is not None and not cut:
            raise LabelError("`share` is for giving a label to a `facets` group")
        if group is not None and cut:
            vector = embed(words_of(vocabulary, kind, name))
            selection = select(con, group, vector, share or SHARE)
    left_out = [parse_target(item, known) for item in exclude or []]
    chosen = without(chosen, left_out)
    if selection is not None:
        kept = set(selection.kept)
        chosen = [target for target in chosen if target in kept]

    def write(preview: bool) -> dict[str, Any]:
        return assign(place.folder, known, chosen, kind, name, remove, preview)

    result = write(True)
    if result["changed"] and not dry_run:
        with place.writing():
            result = write(False)
    answer = LabelAssignment(
        label=name,
        kind=kind,
        written=bool(result["changed"]) and not dry_run,
        **result,
    )
    if selection is not None:
        answer.left_out = selection.left_out
        if dry_run:
            answer.examples = [LabelExample(**item) for item in selection.examples]
    if answer.written:
        answer.next = _NEXT
    return answer


def _require_list(name: str, items: Sequence[str] | None, least: int) -> None:
    """Refuse what the MCP tool refuses.

    Raises:
        LabelError: a text instead of a list, or a wrong number of items.
    """
    if items is None:
        return
    if isinstance(items, str):
        raise LabelError(f"`{name}` is a list of locators, not one text")
    if not least <= len(items) <= MAX_TARGETS:
        count = f"from {least} to" if least else "at most"
        raise LabelError(f"give {count} {MAX_TARGETS} `{name}`, not {len(items)}")


def update_vocabulary(
    store: VectorStore,
    changes: Sequence[Change | Mapping[str, Any]],
    dry_run: bool = False,
) -> VocabularyUpdate:
    """Add topics, concepts or aliases to the vocabulary, as the MCP tool does.

    Existing entries stay as they are. All the changes are applied, or none. The
    manifest of ``store`` tells where the vocabulary is. ``mcp.write`` is not
    needed: it protects a person from an agent, so ask for an approval yourself.
    With ``dry_run``, the answer has the text to be added, and nothing is written.

    Raises:
        LabelError: a change breaks a rule, another writer is at work, a file
            cannot be written, or the store has no manifest.
    """
    place = Place.of(store.settings)
    if not 1 <= len(changes) <= MAX_CHANGES:
        raise LabelError(f"give from 1 to {MAX_CHANGES} `changes`, not {len(changes)}")
    try:
        checked = [Change.model_validate(change) for change in changes]
    except ValidationError as error:
        raise LabelError(str(error)) from error
    return extend(place, checked, dry_run)


def assign_labels(
    store: VectorStore,
    label: str,
    group: str | None = None,
    targets: Sequence[str] | None = None,
    exclude: Sequence[str] | None = None,
    share: float | None = None,
    remove: bool = False,
    dry_run: bool = False,
) -> LabelAssignment:
    """Give a label to documents or sections, as the MCP tool does.

    It is written next to the documents, which do not change. Filters see it
    after the next :func:`~duckdb_vectors.index_folder`. ``label`` is a topic, or a
    concept id, of the vocabulary. ``group`` is a group of a draft of
    :func:`~duckdb_vectors.cluster_documents`; or give ``targets``, locators or
    ``locator#section_path``. ``exclude`` leaves members out. ``share`` is the part
    of a ``facets`` group to label, the sections that fit best, 0.25 by default.
    ``remove`` takes away a label given by this function.

    Raises:
        LabelError: an unknown label or group, a wrong request, another writer at
            work, or a store without a manifest.
        CatalogError: nothing was indexed.
    """
    place = Place.of(store.settings)
    _require_list("targets", targets, 1)
    _require_list("exclude", exclude, 0)
    if share is not None and not 0 < share <= 1:
        raise LabelError(f"`share` is above 0 and at most 1, not {share:g}")
    return label_targets(
        place,
        lambda: contextlib.nullcontext(store._con),
        lambda words: embed_queries(store.embedder, [words])[0],
        label,
        group,
        targets,
        exclude,
        share,
        remove,
        dry_run,
    )
