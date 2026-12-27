# Contract: Python interface of the memory

Public names, exported by `duckdb_vectors`: `Memory`, `NewNote`, `Note`, `NoteLinks`, `MemoryRefusedError`. The MCP tools of phase 2 call the same methods.

```python
class NewNote(BaseModel):
    text: str
    title: str
    kind: str           # episodic, semantic or procedural: listed in the JSON schema
    keywords: list[str]
    tags: list[str]
    context: str
    observed: datetime.datetime | datetime.date | None = None
    origin: list[str] = []
    links: NoteLinks = NoteLinks()

class Note(NewNote):
    id: str
    created: datetime.datetime
    status: Literal["active", "superseded", "retired"]
    revision: int
    version: str        # to give back in a correction
    updated: datetime.datetime
    updated_by: Literal["agent", "person"]
    locator: str        # to cite, and to read with `get`

class Written(BaseModel):
    note: Note
    outcome: Literal["written", "corrected", "exists", "planned"]
    searchable: bool
    reason: str = ""    # why it is not searchable yet

class Memory:
    def __init__(self, store: VectorStore, manifest: Manifest) -> None: ...

    def write(self, notes: Sequence[NewNote], by: Author = "agent",
              dry_run: bool = False) -> list[Written]: ...

    def correct(self, id: str, version: str, *,
                keywords: list[str] | None = None, tags: list[str] | None = None,
                context: str | None = None, status: Status | None = None,
                links: NoteLinks | None = None, by: Author = "agent",
                dry_run: bool = False) -> Written: ...

    def get(self, id: str) -> Note: ...

    def search(self, query: str, top_k: int | None = None,
               status: Status | None = "active",
               filter: dict | None = None) -> list[tuple[Note, float]]: ...
```

## Behaviour

| Call | Rule |
| --- | --- |
| `Memory(...)` | Raises `MemoryRefusedError` when the manifest has no `memory`, or when its folder is outside the pages or ignored by the walk |
| `write` | 1 to 20 notes, all or nothing. A note may link to another one that exists before the call |
| `write`, same text as an active note | `exists`, with the first note. The other notes of the call are written |
| `correct` | What is not given does not change. `links` replaces all the links of the note |
| `correct`, nothing changes | The note as it is, and the same revision |
| `kind`, wrong value | Refused with `invalid`, beside every other problem of the call, and not by Pydantic one note at a time |
| `dry_run` | Same checks and same refusals. `planned`, with the id and the locator, and no change |
| `search` | The search of the store, limited to the notes. `status=None` gives all of them. Links are not followed |
| `store.query` | Finds notes among documents, as before, with filters such as `{"memory.kind": "semantic"}` |

## Refusals

`MemoryRefusedError` is a `ValueError`. It has a `code` for programs, a message that says what to do, and `current` for a conflict.

| Code | When |
| --- | --- |
| `no-memory` | No section `memory` in the manifest |
| `read-only` | `memory.write` is off. The message names the setting |
| `outside` | A path leads outside the memory folder |
| `ignored` | The folder is excluded by `.gitignore` or by the rules of the walk |
| `invalid` | Rules of the form. The message lists every problem of every note |
| `unknown-note` | Unknown id, or unknown target of a link. The message gives the closest ids |
| `conflict` | The version is not the current one. `current` is the note as it is now |
| `ambiguous` | Two files have this id |
| `loop` | A link `supersedes` would come back to the note |
| `busy` | The lock was not free within `lock_timeout`. Nothing is written |

A note that is written and cannot be indexed is not a refusal: `searchable` is false, with the reason.

## Indexing

```python
def index_files(store: VectorStore, folder: str | Path,
                paths: Iterable[Path], chunker: Chunker | None = None) -> IndexReport
```

Indexes the files given, with the ids that a full run gives them, and removes nothing. `index_folder` keeps its signature. Its report can have the new reason `invalid_note`.
