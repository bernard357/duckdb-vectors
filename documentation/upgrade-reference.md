---
sidebar_label: Upgrade notes
description: "What to change in your code, commands, SQL, agents and files when you install a newer release, starting with source, renamed locator."
---
# Upgrade notes

This page says what to change when you install a newer release. It is organized by what you use, and covers the changes after v261216. [CHANGES.md](https://github.com/bernard357/duckdb-vectors/blob/main/CHANGES.md) lists what is new in each release.

## Steps for every upgrade

1. Copy the database file. A newer release changes it the first time that it opens it, and an older release cannot read it after that.
2. Install the new release, then run `duckdb-vectors index`. On our sample, no text was embedded again.
3. If the file is shipped read-only, for example in an image, build it again with the new release. A read-only file cannot be upgraded, and the search stops with an error that says so.

The safest way is to [build a new file](refresh-documents-procedure#step-3-erase-a-document-for-good) and to replace the old one.

## Versions of a file

A database file has two versions, so that another release does not misread it.

| Version | Now | What it protects from |
| --- | --- | --- |
| Schema, `schema_version` in the table `index_state` | `2` | A release that finds a higher version raises `NewerSchemaError`, and changes nothing. A release up to v261223 does not check it |
| Storage, set when the file is created | `v2.0.0` | A later DuckDB keeps writing the file in the form that DuckDB 2.0 reads |

- __Nothing to do for your files.__ A file without a schema version gets one the first time that it is opened for writing. A read-only file without one still works, if its tables are current.
- __An existing file keeps its storage version.__ To change it, build a new file.

## From `source` to `locator`

The name of a document is now its `locator`, and starts with where it comes from: `file://faq/billing.md` for a file, `memory://notes` for a text added by a program. The old `source` was the path alone, `faq/billing.md`.

| Where | Before | Now | Old name still works? |
| --- | --- | --- | --- |
| Python, a chunk | `hit.chunk.source` | `hit.chunk.locator` | __No__: `AttributeError` |
| Python, a new chunk | `Chunk(source=...)` | `Chunk(locator=...)` | __No__: ignored with no message, then `put_vectors` refuses the chunk |
| Python, `add_texts` | `source="notes.md"` | `locator="memory://notes.md"` | Yes, for one release. The `locator` is then `file://notes.md` |
| Python, `VectorStore` | `chunks_of_source`, `source_slugs` | `chunks_of_locator`, `locator_slugs` | Yes, for one release |
| Command line, JSON of `search` | `chunk.source` | `chunk.locator` | __No__ |
| Command line, `status` | `--sources` | `--documents` | Yes, for one release |
| SQL, views `kb_chunks` and `kb_documents` | `source` | `locator` | Yes, for one release |
| SQL, table `chunks` | `source` | `locator` | __No__. Use the views |
| MCP, results of `search` | `source` | `locator` | __No__ |
| Tags and filters | `document.path` | `document.locator` | Yes |

To get the old value from the new one, remove the text before and including `://`.

__Index again after the upgrade.__ Until then, a file that is not found from the current folder is named `memory://legacy/...`. The next `index` gives it its `file://` name. A text that a program added under `source` keeps `memory://legacy/...`: add it again with a `locator`, and delete the old one.

## The filter `text`

`text` is now the text of a passage in the filters of the MCP tools, of `search --filter` and of the TypeScript SDK. If your documents have an attribute named `text`, write `$.text` to filter on it. In Python, `query` changes only with `fields=True`.

## Clusters

There is one way to [explore a corpus](document-clustering-workbook): clusters of passages, the same from the command line, an agent and Python. The former ways are gone, without an alias.

| Before | Now |
| --- | --- |
| `dv cluster` | `dv explore`, which needs no threshold |
| `cluster_documents` in Python and MCP | `cluster_chunks`, without `kind` |
| `kind="categories"` or `kind="facets"` | Nothing to choose: a document can be in several clusters |
| `kind="revisions"` | No replacement |
| Ids such as `categories/1` | `corpus/1` |
| Fields `kind`, `members`, `ungrouped` and `sections` of the answers | `chunks`, `documents` and `main_documents`. Each chunk is in a cluster, and the number 0 is gone |
| Attributes `cluster` and `cluster_label` | The filter `{"cluster_group": {"eq": "corpus/1"}}`. An attribute of your own named `cluster` stays |
| View `kb_clusters` | The [table `cluster_members`](document-clustering-workbook#how-does-a-person-query-it-in-duckdb) |
| `pinned_clusters` in the report of `index_folder` | No replacement |

- __Your drafts of groups are not kept.__ They are deleted when you first run `dv explore` or `cluster_chunks`. Labels already given stay.
- __The next `index` removes the attributes__ that `dv cluster` wrote.
- __`assign_labels` with a `group` labels sections__, and only the quarter that fits best. Set `share=1` for all.

## MCP tools

The tools of the first column are gone, without an alias. Agents discover the new ones when they connect. Change your prompts, your skills, and the lists of allowed tools in the configuration of your clients. The [MCP reference](mcp-reference) describes the new tools.

| Before | Now |
| --- | --- |
| `report` | `describe_database`. For the locators: `list_documents` |
| `schema` | `describe_attributes`. A name no longer starts with `$.` |
| `stat(attributes)` | `describe_attributes(names)`. For all the values: `list_values` |
| `find` | `list_chunks`. The order `stamp` is now `indexed_at`, and `locator` is `reading`, the default. `title` and `chunk_id` have no replacement |
| `get(locator)` | `read_document(reference)` |
| `count` | `count_documents`, which gives documents and chunks |
| `count(group_by)` | `list_values(attribute)` |
| `documents(prefix)` | `list_documents`, with the filter `{"locator": {"prefix": ...}}` |
| `vocabulary` | `list_concepts`. Its ids work in a filter, with `under` for a whole branch |
| `cluster`, or `cluster_documents` | `cluster_chunks`, which groups passages and saves a named draft. See [Clusters](#clusters) |
| `clusters` | `describe_clusters`. For the members: `list_documents`, with the filter `{"cluster_group": {"eq": ...}}` |

- __`search` returns no `metadata` nor `source`.__ Name the `attributes` that you need, and read `locator`.
- __In MCP filters, `title` is the heading of the section.__ A front matter attribute named `title` is `$.title`.
- __`describe_database` has `cluster_drafts`__ in place of `clustering`.
- __An agent can write labels, only if you allow it.__ `update_vocabulary` and `assign_labels` exist with [`mcp.write: true`](mcp-reference#write-approved-labels) in the manifest. An older release does not read these labels as topics or concepts: it shows them as an attribute named `assigned`.
- __With a memory of notes, `search` leaves out the replaced ones.__ A note that is superseded or retired comes back only with a filter on `memory.status`. The server also has `recall` and `review_memory`, and two prompts. Without a section [`memory`](settings-reference#memory-of-notes), nothing changes.
- __With `memory.write: true`, an agent keeps decisions without being asked.__ The server now says so in its instructions. The installed skill `memory-duckdb-vectors` can stay or go.
- __Counts are about documents.__ `count_documents` matches a document as a whole, so two conditions can hold in two sections. The number of chunks is that of the matching documents, not of the matching chunks.
- __`list_concepts` and `under` need a new `index`.__ Until then, they say so.
- __Times are in UTC.__ `indexed_at` was in the local time of the machine. The time of a document is corrected when it is indexed again.

## Agent skills

An installed skill is a copy, and does not follow a new name. `gh skill update` says nothing about it either. Delete the folders of the first column from the skills of your agent, then install the new ones. With both, an agent may open the old one.

| Before | Now |
| --- | --- |
| `search-duckdb-vectors` | `duckdb-vectors`, for every tool on documents: search, read, count, index, group and label |
| `remember-duckdb-vectors` and `curate-memory-duckdb-vectors` | `memory-duckdb-vectors`, which keeps notes and tidies them |

For `search-duckdb-vectors` in Claude Code, with `gh` 2.90.0 or later:

```shell
$ rm -r .claude/skills/search-duckdb-vectors
$ gh skill install bernard357/duckdb-vectors duckdb-vectors --agent claude-code
```

Or with Node 22.20 or later, if you installed it with `npx skills`:

```shell
$ npx skills remove search-duckdb-vectors
$ npx skills add bernard357/duckdb-vectors/skills --skill duckdb-vectors --agent claude-code
```

[Another agent, or neither tool](agents-reference#installation).

## Command line

| Before | Now |
| --- | --- |
| `index FOLDER` read the folder only | It reads the sub-folders too. `--no-recursive` keeps the former behaviour |
| `report` | `status`. `report` still runs, with a warning |
| `init-skos` | `assess-skos`. `init-skos` still runs, with a warning |
| `--db`, `--backend` | `--database`, `--embeddings`. The old names still work |
| Models `fastembed:...` and `hf:...` | `local:...` and `huggingface:...`. The old names still work |
| `DUCKDB_VECTORS_DB_PATH`, `DUCKDB_VECTORS_BACKEND` | `DUCKDB_VECTORS_DATABASE`, `DUCKDB_VECTORS_EMBEDDINGS`. The old names still work |

## Python

- __Python 3.12, 3.13 or 3.14 is needed.__ On 3.13 and 3.14, `pip` installed the old release 261019, with no error: run `pip install --upgrade duckdb-vectors`, then check the result with `duckdb-vectors --version`. Python 3.15 is [not supported yet](quickstart-tutorial#step-1-install-the-package).
- `index_folder` reads the sub-folders. Pass `recursive=False` to keep the former behaviour.
- A search with another model than the one that built the file raises `EmbeddingMismatchError`, where it returned meaningless results. A file built by an older release has no recorded model until its next `index`.
- A mistake in your own ranking SQL raises an error, where it returned no result. `{distance}` is refused in `text_sql`.
- Several threads can share one store.
- ONNX Runtime no longer sends usage data. If your program loads `onnxruntime` before `duckdb_vectors`, set `ORT_DISABLE_TELEMETRY=1` yourself.

## Filters

These corrections change the results of `query`, `query_vectors` and the MCP tools. Remove any workaround.

| Filter | Before | Now |
| --- | --- | --- |
| `ne`, `nin` | Kept the chunks that they should leave out | Leave them out |
| A list written without `[*]`, such as `topics` | No result in Python and in the MCP `search` | Same as `topics[*]` |
| A list of mixed types, such as `["staff", 3]` | A database error, or missing results | Each value matches by its own type |
| An unknown attribute in the MCP `search` | No result | An error with the valid names |

## Index

- __Files and folders whose name starts with a dot are left out.__ The next `index` removes their passages, and counts them as `hidden`. To keep a folder, name it in the manifest, such as `indexing.include: [".github/"]`.
- __`indexing.ignore` adds to the shipped list.__ It replaced the list, so a manifest with one pattern also indexed `node_modules` or `*.lock`. The next `index` removes these passages. If you relied on it, name the folder in `indexing.include`, or drop a shipped pattern with `!`, such as `ignore: ["!vendor"]`. In Python, `WalkRules(ignore=...)` is still the whole list.
- __`annotate` reads the same files as `index`.__ It ignored `.gitignore`, the section `indexing` and `recursive: false`. The annotations already written for a page that is now left out stay in its file, and are no longer updated nor checked.
- __The evaluation reads the same files as `index`.__ It ignored the section `indexing` and `recursive: false`. If your manifest sets one of them, run the baseline again before you compare with an older result, and run `pool-passages` and `judge-passages` again when your questions are in `validation.json`. `evaluate-campaign` refuses a scenario that sets them to another value than the baseline.
- __More files are read:__ Word, Excel and PowerPoint files, OpenDocument files, HTML and XML pages, and mail. Files up to 5 MiB are read, instead of 512 KiB. To keep the former limit, set `indexing.max_file_bytes: 524288`.
- __Documents out of reach are kept.__ A missing folder, or a folder with nothing left to index, emptied the index with no error. `index` now stops with an error, and `index_folder` raises one. To empty the index on purpose, use `--allow-empty`, or `allow_empty=True` in Python. The passages of a file that cannot be read stay too.
- __Scanned pages are read by another OCR engine.__ `rapidocr` replaces `rapidocr-onnxruntime`, and still needs no network. The text of a scanned page can change, and the next `index` then embeds it again. You can remove the former engine with `pip uninstall rapidocr-onnxruntime`. Leave `opencv-python` in place: it shares its files with `opencv-python-headless`, which is now used.
- __The keyword search keeps digits.__ They were dropped, so `E404` also found `E500`, and `404` found nothing. The next `index` rebuilds the keyword index of your file, and embeds nothing again. Until then, and in a read-only file, the search answers as before, with no error. The order of some results changes.
- __A new column, `note_tags`.__ The first time that it opens a file for writing, this release adds it to the table `chunks`. It is empty without a [memory of notes](settings-reference#memory-of-notes), and your results do not change.
- __`cluster_group` is a group in every Python filter.__ It names a group of a [draft](document-clustering-workbook#how-do-you-group-from-python), as in the MCP tools. If your documents have an attribute with this name, write `$.cluster_group` in the `filter` of `query` and `query_vectors`. This form also works in the former releases.
- __A new reserved key, `memory`.__ Without a memory, a page of yours that has it in its front matter keeps it as an attribute, with no other effect.
- __Code is cut on its functions and classes__, with no extra to install. The first `index` cuts the code files again, so the identifiers of their chunks change.
- __SKOS concepts work with no extra to install.__ The extra `skos` is gone: remove its name from your requirements files, and write `duckdb-vectors` in place of `duckdb-vectors[skos]`. With the old name, `pip` and `uv` still install the package, with a warning.

## Manifest

These keys were removed before v261216. A manifest that still has one stops with a message:

| Before | Now |
| --- | --- |
| `tags` | `prefix.fields`, `suffix.fields` and `bm25` |
| `chunking.footnotes`, `chunking.note_words` | `suffix.fields` with `notes: $.notes` |

The settings `tag_fields` and `tag_bm25`, and the variables `DUCKDB_VECTORS_TAG_FIELDS` and `DUCKDB_VECTORS_TAG_BM25`, were removed too. Use `prefix_fields` and `bm25`. The files `skos.ttl` and `skos.yaml` are still read, with a warning: rename them to `.skos.ttl` and `.skos.yaml`.

## Former `make` targets

Early versions ran these steps with `make` from a clone of the repository.

| Before | Now |
| --- | --- |
| `make kb-context` | `annotate` |
| `make kb-context KB_ARGS=--check` | `annotate --check` |
| `make kb-sidematter` | `move-tags-to-sidematter` |
| `make kb-sidematter KB_ARGS=--reverse` | `move-tags-to-frontmatter` |
| `make kb-validation STEP=local`, `STEP=contextual` | `generate-questions --local N`, `--contextual N` |
| `make kb-validation STEP=import` | `import-questions FILE` |
| `make kb-validation STEP=split` | `split-questions` |
| `make kb-validation STEP=pool` | `pool-passages` |
| `make kb-validation STEP=judge` | `judge-passages` |
| `make kb-validation STEP=audit` | `audit-judge` |
| `make kb-validation STEP=kappa` | `score-audit` |
| `make kb-evaluate` | `evaluate-retrieval` |

## See also

- [Run in production](production-workbook#how-do-upgrades-work): plan an upgrade with several replicas.
- [Settings](settings-reference): the current names.
- [Python API](python-api-reference): the current signatures.
