---
description: "Every public method of VectorStore and every function of the package, with its signature, its arguments, their defaults and what it returns."
budget: 4400
---
# Python API

The package runs in your process, with no server. `VectorStore` reads and writes one database file, and `index_folder` fills it from a folder. The signatures on this page come from the code of this release.

## Example

```python
from duckdb_vectors import VectorStore

store = VectorStore(db_path="vectors.duckdb", backend="local:minishlab/potion-multilingual-128M")
store.add_texts(
    ids=["doc:0", "doc:1"],
    texts=["an in-process analytical database", "vectors capture similarity"],
    metadatas=[{"kind": "intro"}, {"kind": "intro"}],
    locator="memory://doc.md",
)
for hit in store.query("embedded database", top_k=3):
    print(hit.score, hit.fragment, hit.chunk.locator, hit.chunk.text)
store.close()
```

## Open a database

### VectorStore

The file is opened on first use. Several threads can [share one store](production-workbook#can-i-use-it-from-several-threads).

<!-- signature: VectorStore -->

```text
VectorStore(
    db_path: str | None = None,
    backend: str | None = None,
    embedder: Embedder | None = None,
    settings: Settings | None = None,
    embeddings: str | None = None,
    manifest: Manifest | str | PathLike[str] | None = None,
)
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `db_path` | `None` | The DuckDB file. `None` means the `database` setting, `vectors.duckdb`. |
| `backend` | `None` | The [embedding model](embedders-reference), such as `local:BAAI/bge-small-en-v1.5`. `None` means the setting. |
| `embedder` | `None` | An `Embedder` object to use as it is, instead of a model name. |
| `settings` | `None` | A complete `Settings` object, instead of the other arguments. |
| `embeddings` | `None` | Another name of `backend`. |
| `manifest` | `None` | A [manifest](settings-reference#the-manifest), or the path of one. It is never looked for by itself. |

Two properties: `store.read_only` is true when the file cannot be written, and `store.dimensions` is the length of the vectors.

## Search

### query

Searches by meaning and by keyword, and merges the two rankings. This is the method to use first.

<!-- signature: query -->

```text
query(
    text: str,
    top_k: int | None = None,
    filter: dict | None = None,
    hybrid: bool = True,
    vector_sql: str | None = None,
    text_sql: str | None = None,
    fields: bool = False,
    concepts: Mapping[str, str] | None = None,
    groups: Iterable[str] | None = None,
    current_notes: bool = False,
) -> list[SearchResult]
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `text` | required | The question, or the words to find. |
| `top_k` | `None` | Number of results. `None` means the `top_k` [setting](settings-reference), 20. |
| `filter` | `None` | Keep only the chunks that match this [filter](filters-reference). |
| `hybrid` | `True` | `False` searches by meaning only. |
| `vector_sql` | `None` | Your own [ranking SQL](ranking-sql-reference) for the search by meaning. It replaces `filter`. |
| `text_sql` | `None` | Your own ranking SQL for the keyword search. It replaces `filter`. |
| `fields` | `False` | `True` reads `text`, `locator`, `title`, `position` and `indexed_at` in `filter` as the fields of the chunk. `$.title` is then the attribute. |
| `concepts` | `None` | The IRI of each SKOS concept id, for the operator `under` in `filter`. |
| `groups` | `None` | The group ids that `cluster_group` may name in `filter`. `None` reads them from the saved [drafts](#group-similar-passages). |
| `current_notes` | `False` | Leave out superseded and retired [notes](#keep-notes). |

```python
hits = store.query("refund window", top_k=5, filter={"kind": "faq"})
```

To keep only the passages with an [exact string or expression](filters-reference#exact-strings-and-expressions), filter on `text`:

```python
hits = store.query("errors", filter={"text": {"contains": "E404"}}, fields=True)
```

### query_vectors

Searches by meaning with a vector that you have already computed, for example with `store.embedder.embed(["text"])[0]`.

<!-- signature: query_vectors -->

```text
query_vectors(
    embedding: list[float],
    top_k: int | None = None,
    filter: dict | None = None,
    vector_sql: str | None = None,
) -> list[SearchResult]
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `embedding` | required | The vector of the question, of the same length as those of the file. |
| `top_k` | `None` | Number of results. `None` means the `top_k` [setting](settings-reference), 20. |
| `filter` | `None` | Keep only the chunks that match this [filter](filters-reference). |
| `vector_sql` | `None` | Your own ranking SQL. It replaces `filter`. |

### format_context

Lays the results out for the prompt of a language model, numbered, with citation markers.

<!-- signature: format_context -->

```text
format_context(
    results: list[SearchResult],
    instruction: bool = True,
) -> str
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `results` | required | The results of a search. |
| `instruction` | `True` | Add the sentence that asks the model to cite. |

```python
from duckdb_vectors import format_context

print(format_context(store.query("refund window", filter={"kind": "faq"})))
```

### Results

A search returns a list of `SearchResult`, best first:

| Field | Meaning |
| --- | --- |
| `chunk` | The passage, a `Chunk`. |
| `score` | Higher is better. Compare scores within one search only. |
| `vector_rank`, `text_rank` | Its rank in each ranking, or `None` if it is absent from it. |
| `fragment` | A short name to quote, such as `faq-billing#3`. |

A `Chunk` has these fields:

| Field | Meaning |
| --- | --- |
| `chunk_id` | Its identifier in the database. |
| `text` | The text. |
| `locator` | The document: `file://faq/billing.md`, or `memory://notes`. |
| `position` | Its place in the document, in reading order. Sections count from 0, and the text before the first heading of a Markdown page is below 0. |
| `title` | The heading of the section, the title of the document for text before the first heading, or `Page N` for a PDF file. |
| `metadata` | The front matter of the page, and what `index` adds. |
| `etag` | A digest of the text and the model, used to skip what has not changed. |

## Index a folder

### index_folder

Reads the files of a folder, cuts them, and writes the chunks. It embeds only what changed since the last run, and removes the chunks of the files that are gone.

<!-- signature: index_folder -->

```text
index_folder(
    store: VectorStore,
    folder: str | Path,
    chunker: Chunker | None = None,
    recursive: bool = True,
    exclude: Iterable[str | Path] = (),
    rules: WalkRules | None = None,
    batch_size: int | None = None,
    progress: Callable[[IndexProgress], bool | None] | None = None,
    workers: int = 16,
    allow_empty: bool = False,
) -> IndexReport
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `store` | required | The `VectorStore` to fill. |
| `folder` | required | The folder to read. |
| `chunker` | `None` | The [chunker](chunkers-reference) to use for all files. `None` picks one by type of file. |
| `recursive` | `True` | Read the sub-folders too. |
| `exclude` | `()` | Files and folders to leave out. |
| `rules` | `None` | The rules of the `indexing` [settings](settings-reference#files-indexed), as a `WalkRules` object. |
| `batch_size` | `None` | Smallest number of chunks to write at once. |
| `progress` | `None` | A function called at the start and after each batch. If it returns `False`, the run stops at the end of the batch. |
| `workers` | `16` | Files read ahead, for a slow network folder. |
| `allow_empty` | `False` | Accept a folder with nothing to index, and remove all its files from the index. |

It returns an `IndexReport`:

| Field | Meaning |
| --- | --- |
| `files`, `chunks` | What the folder holds. |
| `embedded`, `reused` | Chunks embedded in this run, and chunks that kept their vector. |
| `written`, `pruned` | Rows written, and rows removed. |
| `skipped` | Number of files left out, for each reason. |
| `skipped_files` | The first ones, as `SkippedFile` objects with `path`, `size` and `reason`. The path `.` is the folder itself. |

A file or a sub-folder that cannot be read keeps its passages in the index until a later run reads it, or finds it deleted. The report names it with the reason `unreadable`. A mail archive with a damaged message is named too, and the passages of that message stay.

## Group similar passages

These two functions do what the [MCP tools](mcp-reference#group-passages-from-the-agent) of the same names do, with the same arguments, defaults and answers. A call seen in the log of an agent can be repeated in Python as it is. [Explore a corpus](document-clustering-workbook) explains the groups.

```python
from duckdb_vectors import VectorStore, cluster_chunks, describe_clusters

with VectorStore(db_path="kb.duckdb") as store:
    draft = cluster_chunks(store)
    for group in describe_clusters(store, draft.name).groups:
        print(group.id, group.chunks, group.terms)
    hits = store.query("refund", filter={"cluster_group": {"eq": "corpus/1"}})
```

### cluster_chunks

Groups similar chunks into a named draft. No document changes, and no language model is called.

<!-- signature: cluster_chunks -->

```text
cluster_chunks(
    store: VectorStore,
    filters: Mapping[str, Any] | None = None,
    groups: int | None = None,
    name: str | None = None,
    dry_run: bool = False,
    delete: bool = False,
) -> ClusterDraft | ClusterDeletion
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `store` | required | The `VectorStore` that holds the documents. |
| `filters` | `None` | Group a part only. It is a [filter](filters-reference#filters-of-the-mcp-tools) of the MCP tools: the built-in fields work, and an unknown attribute is an error. |
| `groups` | `None` | Maximum number of groups, from 2 to 100. `None` [follows the number of chunks](document-clustering-workbook#how-many-clusters-are-there). |
| `name` | `None` | Name of the draft, replaced if it exists. `None` means `corpus`. |
| `dry_run` | `False` | Return the groups, and save nothing. |
| `delete` | `False` | Delete the draft `name` instead. |

It returns a `ClusterDraft`, with the fields of the [MCP answer](mcp-reference#the-shape-of-a-cluster-chunks-result), or a `ClusterDeletion`, with `name` and `deleted`, when `delete=True`. `replaced` is `None` with `dry_run`, and `model_dump()` leaves it out.

### describe_clusters

Tells what each group of a draft is about, so that you can name it. Without `name`, it lists the drafts.

<!-- signature: describe_clusters -->

```text
describe_clusters(
    store: VectorStore,
    name: str | None = None,
    groups: Iterable[str | int] | None = None,
) -> ClusterDrafts | ClusterDescription
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `store` | required | The `VectorStore` that holds the draft. |
| `name` | `None` | The draft to describe. `None` lists the saved drafts. |
| `groups` | `None` | Ids or numbers of the groups to describe. `None` means the ten largest. The MCP tool takes at most 20, and Python has no limit. |

With a name, it returns a `ClusterDescription`, and without one a `ClusterDrafts`, with the fields of the [MCP answer](mcp-reference#the-shape-of-a-describe-clusters-result).

### profile_corpus

Tells the shape of the corpus: the formats and their sizes, the copies, and the Markdown pages with no heading. It reads the index only, and calls no model.

<!-- signature: profile_corpus -->

```text
profile_corpus(
    store: 'VectorStore',
) -> CorpusProfile
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `store` | required | The `VectorStore` that holds the documents. |

It returns a `CorpusProfile`, with the fields of `profile` in the [MCP answer](mcp-reference#the-shape-of-a-describe-database-result). It raises `CatalogError` when nothing is indexed.

## Label documents

These two functions do what the [MCP tools](mcp-reference#write-approved-labels) of the same names do, with the same arguments, defaults and answers. They write files next to the documents, and filters see the labels after the next `index_folder`. The store needs a [manifest](settings-reference#the-manifest), which names the folder of the documents. `mcp.write` is not needed, since it protects a person from an agent: ask a person to approve the labels before you write them.

```python
from duckdb_vectors import VectorStore, assign_labels, index_folder, update_vocabulary

with VectorStore(manifest=".duckdb-vectors.yaml") as store:
    update_vocabulary(store, [{"add": "topic", "label": "Refunds"}])
    print(assign_labels(store, "Refunds", group="corpus/1", dry_run=True).documents)
    assign_labels(store, "Refunds", group="corpus/1")
    index_folder(store, store.settings.pages)
```

### update_vocabulary

Adds topics, concepts or aliases to the vocabulary. All the changes are applied, or none.

<!-- signature: update_vocabulary -->

```text
update_vocabulary(
    store: VectorStore,
    changes: Sequence[Change | Mapping[str, Any]],
    dry_run: bool = False,
) -> VocabularyUpdate
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `store` | required | A `VectorStore` opened with a manifest. |
| `changes` | required | From 1 to 50 dictionaries, or `Change` objects, with the fields of the [MCP tool](mcp-reference#the-shape-of-an-update-vocabulary-result). |
| `dry_run` | `False` | Return the text to be added, and write nothing. |

It returns a `VocabularyUpdate`, with `written`, `files`, `entries`, and `text` for a dry run.

### assign_labels

Gives a label of the vocabulary to documents, sections or a group, or takes it away.

<!-- signature: assign_labels -->

```text
assign_labels(
    store: VectorStore,
    label: str,
    group: str | None = None,
    targets: Sequence[str] | None = None,
    exclude: Sequence[str] | None = None,
    share: float | None = None,
    remove: bool = False,
    dry_run: bool = False,
) -> LabelAssignment
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `store` | required | A `VectorStore` opened with a manifest, on an indexed folder. |
| `label` | required | A topic, or a concept id, of the vocabulary. |
| `group` | `None` | A group of `cluster_chunks`, such as `corpus/1`. Give `group` or `targets`. |
| `targets` | `None` | From 1 to 200 locators, or `locator#section_path`, or `locator#page` for a PDF. |
| `exclude` | `None` | Members to leave out, written as `targets`. |
| `share` | `None` | The part of the `group` that gets the label, the best sections first. `None` means 0.25. |
| `remove` | `False` | Take away a label given by this function. |
| `dry_run` | `False` | Return what would change, and write nothing. |

It returns a `LabelAssignment`, with the fields of the [MCP answer](mcp-reference#the-shape-of-an-assign-labels-result). A field that does not apply is `None`, and `model_dump()` leaves it out. A file that cannot change is in `skipped`, and the others go on.

## Keep notes

A `Memory` holds the notes of an agent, when the manifest has a [section `memory`](settings-reference#memory-of-notes). A note is a Markdown file that is written once, with a sidematter file for what can be corrected. The files are the truth: after an `index`, a lost database gives the same notes. Your agent writes the text and the attributes, and no language model is called here.

```python
from duckdb_vectors import Memory, NewNote, VectorStore
from duckdb_vectors.manifest import load_manifest

manifest = load_manifest(".")
with VectorStore(manifest=manifest) as store:
    memory = Memory(store, manifest)
    [written] = memory.write([
        NewNote(
            title="Refund delay",
            text="Refunds take 30 days for consumers.",
            kind="semantic",
            keywords=["refund", "delay", "consumer"],
            tags=["billing"],
            context="Rule on refunds, given by the finance team.",
        )
    ])
    for note, score in memory.search("how long for a refund"):
        print(note.locator, note.text)
    memory.correct(written.note.id, written.note.version, tags=["billing", "rules"])
```

| Method | What it does |
| --- | --- |
| `write(notes, by="agent", dry_run=False)` | Writes 1 to 20 notes, all or none. They can be found at once. |
| `correct(id, version, ...)` | Changes `keywords`, `tags`, `context`, `status` or `links`. What is not given stays. `version` is that of the copy that you read. |
| `correct_many(changes)` | Makes 1 to 20 `Correction`, all or none. A note that changed since its version is left aside, as a `conflict`. |
| `get(id)` | The note as its files are now. |
| `search(query, top_k=None, status="active", filter=None)` | Pairs of a note and its score. `status=None` also gives the superseded and retired notes. |
| `recent(top_k=None, status="active", filter=None)` | The latest notes first. |
| `read(ids)` | These notes, whatever their status, then the unknown ids. |
| `linked_from(ids)` | The notes that link to each id, by type. |
| `close_to(notes)`, `close_tags(notes)` | Similar notes, and similar tags, of the notes just written. |
| `review(checks=())` | What to repair, as the tool [`review_memory`](mcp-reference#the-shape-of-a-review-memory-result) finds it. |

`write` and `correct` return `Written` objects: the `note`, its `outcome` (`written`, `corrected`, `exists` for a text that an active note has already, or `planned` with `dry_run`), and `searchable`. When it is false, `reason` says why, and the next `index` finds the note.

| Field of `NewNote` | Rule |
| --- | --- |
| `text`, `title` | At most 300 words and 2,400 characters of text. They never change. |
| `kind` | `episodic` (what happened), `semantic` (what is true) or `procedural` (how to do). |
| `keywords`, `tags`, `context` | 3 to 7 keywords, 1 to 5 tags, and one sentence. They are embedded and found by the keyword search. |
| `observed`, `origin` | Optional: when the fact was seen, and where it comes from. |
| `links` | A `NoteLinks`: ids of other notes, by type. A target under `supersedes` becomes `superseded`, and leaves the default search. |

A `Note` adds `id`, `created`, `status`, `revision`, `version`, `updated`, `updated_by`, `sources` and `locator`. `sources` has a hash of each document of `origin`, renewed by each correction. Its dates are in UTC. When a fact changes, write a new note that supersedes the old one.

A refused call raises `MemoryRefusedError` and writes nothing. Its `code` is one of:

| Code | What to do |
| --- | --- |
| `no-memory`, `read-only`, `ignored`, `outside` | Change the manifest, or the folder that the message names. |
| `invalid` | Correct every problem that the message lists. |
| `unknown-note`, `ambiguous`, `loop` | Give another id. For `ambiguous`, a person must first change one of the two files. |
| `conflict` | Start again from `current`, the note as it is now. |
| `busy` | Try again: another writer held the lock for `lock_timeout` seconds. |

## Add and remove texts

### add_texts

Adds texts that are not files. A text whose identifier exists is replaced.

<!-- signature: add_texts -->

```text
add_texts(
    ids: list[str],
    texts: list[str],
    metadatas: list[dict] | None = None,
    titles: list[str] | None = None,
    locator: str | None = None,
    source: str | None = None,
) -> None
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `ids` | required | One identifier per text. |
| `texts` | required | The texts. |
| `metadatas` | `None` | One dictionary per text. |
| `titles` | `None` | One title per text. |
| `locator` | `None` | The document of all these texts, such as `memory://skills.md`. `None` reads the `locator` key of each metadata. One of the two is needed. |
| `source` | `None` | [Former name](upgrade-reference#from-source-to-locator) of `locator`. |

The keyword index is rebuilt once, when the store closes or at the next search, so many small additions cost one rebuild. Close the store when you have finished writing.

### put_vectors

Adds `Chunk` objects, and computes their vectors. A chunk with the same `chunk_id` is replaced.

<!-- signature: put_vectors -->

```text
put_vectors(
    chunks: list[Chunk],
) -> None
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `chunks` | required | The chunks. Each one needs a `locator`. |

### merge_metadata

Changes the metadata of chunks without embedding them again. Fields that are part of the embedding keep their former value in it.

<!-- signature: merge_metadata -->

```text
merge_metadata(
    updates: dict[str, dict],
) -> None
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `updates` | required | For each `chunk_id`, the keys to set. `None` removes a key. |

### delete_vectors

Removes chunks, and returns how many. The text can [stay in the bytes of the file](refresh-documents-procedure#step-3-erase-a-document-for-good).

<!-- signature: delete_vectors -->

```text
delete_vectors(
    chunk_ids: list[str],
) -> int
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `chunk_ids` | required | The identifiers of the chunks. |

### close

Rebuilds the keyword index if needed, and releases the file.

<!-- signature: close -->

```text
close() -> None
```

<!-- end -->

## Read what is stored

### get_document

Reads one document, with line numbers and a limit. The text comes from the file while it exists, and from the chunks otherwise.

<!-- signature: get_document -->

```text
get_document(
    reference: str,
    from_line: int | None = None,
    max_lines: int | None = None,
    max_bytes: int | None = None,
    line_numbers: bool = True,
) -> DocumentText
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `reference` | required | A path, a short name (`faq-billing`), a fragment (`faq-billing#3`) or a `chunk_id`. |
| `from_line` | `None` | First line, from 1. `None` starts at the chunk, or at the top of the document. |
| `max_lines` | `None` | Largest number of lines. |
| `max_bytes` | `None` | Largest size. `None` means the `get_max_bytes` setting. |
| `line_numbers` | `True` | Write the number of each line. |

The result has the fields `locator`, `slug`, `fragment`, `text`, `total_lines`, `lines_returned`, `next_from_line`, `truncated`, `truncation_reason`, `reassembled` and `stale`.

### get_vectors

Reads chunks by identifier, in the order that you give.

<!-- signature: get_vectors -->

```text
get_vectors(
    chunk_ids: list[str],
) -> list[Chunk]
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `chunk_ids` | required | The identifiers of the chunks. |

### list_vectors

Lists the chunks, by document and position.

<!-- signature: list_vectors -->

```text
list_vectors(
    limit: int | None = None,
) -> list[Chunk]
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `limit` | `None` | Largest number of chunks. `None` lists them all. |

### chunks_of_locator

Reads the chunks of one document, in order.

<!-- signature: chunks_of_locator -->

```text
chunks_of_locator(
    locator: str,
) -> list[Chunk]
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `locator` | required | The document, such as `file://faq/billing.md`. |

### locator_slugs

Gives the short name of each document.

<!-- signature: locator_slugs -->

```text
locator_slugs() -> dict[str, str]
```

<!-- end -->

### attribute_paths

Lists the metadata attributes that a [filter](filters-reference) can use. A list ends with `[*]`, such as `$.topics[*]`. In a filter, leave out the `$.`.

<!-- signature: attribute_paths -->

```text
attribute_paths() -> list[str]
```

<!-- end -->

### count

Counts the chunks.

<!-- signature: count -->

```text
count() -> int
```

<!-- end -->

## Extend the package

### register_chunker

Adds a reader for a type of file. The [chunkers reference](chunkers-reference) shows how to write one.

<!-- signature: register_chunker -->

```text
register_chunker(
    name: str,
    factory: Callable[[str | None], Chunker],
    options: frozenset[str] | None = None,
) -> None
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `name` | required | The name to use in a chunker specification. |
| `factory` | required | A function that builds the chunker. It receives the text after the colon, or `None`. |
| `options` | `None` | The names of the options that the chunker reads. |

### resolve_chunker

Builds a chunker from its specification.

<!-- signature: resolve_chunker -->

```text
resolve_chunker(
    spec: str,
) -> Chunker
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `spec` | required | For example `markdown`. An unknown name raises `ValueError`, with the list of names. |

### register_embedder

Adds an embedding provider. The [embedders reference](embedders-reference) shows how to write one.

<!-- signature: register_embedder -->

```text
register_embedder(
    name: str,
    factory: Callable[[str | None], Embedder],
) -> None
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `name` | required | The prefix to use in the name of a model. |
| `factory` | required | A function that builds the embedder. It receives the text after the colon, or `None`. |

### resolve_embedder

Builds an embedder from the name of a model.

<!-- signature: resolve_embedder -->

```text
resolve_embedder(
    spec: str,
    attributes: Mapping[str, str] | None = None,
) -> Embedder
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `spec` | required | For example `local:BAAI/bge-small-en-v1.5`. |
| `attributes` | `None` | The attributes of the provider, such as its region. |

### build_server

Builds the [MCP server](mcp-reference), to run it from your own program.

<!-- signature: build_server -->

```text
build_server(
    settings: Settings | None = None,
    embedder: Embedder | None = None,
    index_folder: str | None = None,
    recursive: bool | None = None,
    foreground: bool = False,
    pages: str | None = None,
    chunker: Chunker | None = None,
    exclude: Iterable[str | Path] = (),
    sql_folder: Path | None = None,
) -> MCPServer
```

<!-- end -->

| Argument | Default | Meaning |
| --- | --- | --- |
| `settings` | `None` | The `Settings` of the server. `None` reads the environment. |
| `embedder` | `None` | An `Embedder` object to share between calls. |
| `index_folder` | `None` | A folder to index when the server starts. |
| `recursive` | `None` | Read the sub-folders. `None` means the setting, on by default. |
| `foreground` | `False` | Finish indexing before the server answers. |
| `pages` | `None` | The folder of the `index` tool, without indexing it at the start. |
| `chunker` | `None` | The chunker to use. |
| `exclude` | `()` | Files and folders to leave out. |
| `sql_folder` | `None` | Accepted, and not used. |

## Metadata types

Metadata is stored as JSON. A YAML date such as `started: 2026-05-30` is stored as the text `2026-05-30`, and a time as `2026-05-30T10:00:00`. Another value that JSON cannot hold, such as a set, is stored as its `str()`. The keys of a mapping become text. Dates written this way sort correctly, and work in a filter:

```python
hits = store.query("decommissioning", filter={"started": "2026-05-30"})
```

## Errors

| Error | Parent | When |
| --- | --- | --- |
| `CatalogError` | `ValueError` | `cluster_chunks`, `describe_clusters` or `assign_labels` cannot answer: nothing is indexed, or the draft, the group or the name is not valid. The message says what is valid. |
| `LabelError` | `ValueError` | `update_vocabulary` or `assign_labels` refuses a request: an unknown label or group, a change that breaks a rule, a store without a manifest, or another writer at work for too long. Nothing is written. |
| `FilterError` | `ValueError` | A filter has an invalid operator, value or group. |
| `EmbeddingMismatchError` | `ValueError` | The model is not the one that built the file. `index_folder` accepts another model with vectors of the same length, and embeds everything again, the texts of `add_texts` included. |
| `FileNotFoundError`, `NotADirectoryError`, or another `OSError` | | The folder given to `index_folder` is missing, is not a folder, or cannot be read. The index is unchanged. |
| `NewerSchemaError` | `ValueError` | A newer release wrote the file, in a form that this one could misread. The file is unchanged. Upgrade the package, or [index into another file](upgrade-reference#versions-of-a-file). |
| `EmptyFolderError` | `RuntimeError` | `index_folder` found nothing to index, and the database holds files. The index is unchanged. |
| `duckdb_vectors.extensions.ExtensionNotAvailableError` | `RuntimeError` | A DuckDB extension is [missing](setup-air-gapped-procedure). |
| `ReadOnlyDatabaseError` | `PermissionError` | A write on a file that cannot be written, or a search whose keyword index is out of date on such a file. Close the store after the last write, before you ship the file. |
| `MemoryRefusedError` | `ValueError` | A [memory](#keep-notes) refuses a call. Nothing is written. |
| `DatabaseLockedError` | `TimeoutError` | [Another process](settings-reference#database-lock) holds the file for too long. |

## Methods for the package itself

These methods are used by the indexer and the commands. They can change without notice: `changing_embedding_model`, `check_dimensions`, `check_embedding_model`, `delete_attributes`, `embedded_texts`, `graph_namespace`, `keyword_fields_changed`, `read_state`, `refresh_graph`, `release`, `require_writable`, `settle_embedding_model`, `sync_attributes`, `tag_blocks`, `write_state`, `writing` and the function `compute_etag`. The methods `chunks_of_source` and `source_slugs` are [former names](upgrade-reference#from-source-to-locator).

## The package exports

`__all__` names every public export. The table says where each one is documented, or that it is internal.

| Export | Documented in |
| --- | --- |
| `CatalogError` | this page, under [errors](#errors) |
| `Change` | this page, taken by `update_vocabulary` |
| `Chunk` | this page, under [results](#results) |
| `Chunker` | [Chunkers reference](chunkers-reference) |
| `ClusterDeletion` | this page, returned by `cluster_chunks` |
| `ClusterDescription` | this page, returned by `describe_clusters` |
| `ClusterDraft` | this page, returned by `cluster_chunks` |
| `ClusterDrafts` | this page, returned by `describe_clusters` |
| `CompositeChunker` | [Chunkers reference](chunkers-reference) |
| `CorpusProfile` | this page, returned by `profile_corpus` |
| `DatabaseLockedError` | this page, under [errors](#errors) |
| `Embedder` | [Embedders reference](embedders-reference) |
| `EmbeddingMismatchError` | this page, under [errors](#errors) |
| `EmptyFolderError` | this page, under [errors](#errors) |
| `FilterError` | this page, under [errors](#errors) |
| `IndexReport` | this page, returned by `index_folder` |
| `LabelAssignment` | this page, returned by `assign_labels` |
| `LabelError` | this page, under [errors](#errors) |
| `MarkdownChunker` | [Chunkers reference](chunkers-reference) |
| `Memory` | this page, under [notes](#keep-notes) |
| `MemoryRefusedError` | this page, under [notes](#keep-notes) |
| `NewNote` | this page, under [notes](#keep-notes) |
| `NewerSchemaError` | this page, under [errors](#errors) |
| `Note` | this page, under [notes](#keep-notes) |
| `NoteLinks` | this page, under [notes](#keep-notes) |
| `Correction` | this page, under [notes](#keep-notes) |
| `PdfChunker` | [Chunkers reference](chunkers-reference) |
| `ReadOnlyDatabaseError` | this page, under [errors](#errors) |
| `SearchResult` | this page, under [results](#results) |
| `Settings` | [Settings](settings-reference) |
| `SkippedFile` | this page, one file the walk refused |
| `TextChunker` | [Chunkers reference](chunkers-reference) |
| `VectorStore` | this page |
| `VocabularyUpdate` | this page, returned by `update_vocabulary` |
| `assign_labels` | this page |
| `build_server` | this page, and the [MCP reference](mcp-reference) |
| `cluster_chunks` | this page |
| `compute_etag` | internal |
| `describe_clusters` | this page |
| `format_context` | this page |
| `index_folder` | this page |
| `profile_corpus` | this page |
| `register_chunker` | this page, and the [Chunkers reference](chunkers-reference) |
| `register_embedder` | this page, and the [Embedders reference](embedders-reference) |
| `resolve_chunker` | this page, and the [Chunkers reference](chunkers-reference) |
| `resolve_embedder` | this page, and the [Embedders reference](embedders-reference) |
| `update_vocabulary` | this page |

## See also

- [Filters](filters-reference): the operators of `filter`.
- [Settings](settings-reference): the defaults that apply when an argument is `None`.
- [CLI](cli-reference): the same operations from the shell.
- [Ranking SQL](ranking-sql-reference): your own `SELECT`.
