# Data model: read-only TypeScript SDK

The public types are in [contracts/sdk-api.ts](contracts/sdk-api.ts). This page gives what they do not say.

## Tables that the SDK reads

| Table | Used for |
| --- | --- |
| `chunks` | Ranking by vector, text of the hits, readings, list of documents |
| `chunk_attributes` | Filters, list of attributes |
| `index_state` | Keys `schema_version`, `embedding_model`, `keyword_index`, `graph_prefixes` |
| `fts_main_chunks` | Keyword ranking, with the macro stored in the file |
| `concepts`, `concept_edges`, `chunk_subjects` | Operator `under`, when the file has a SKOS scheme |

A change of these tables in Python is a change of the contract. It raises `SCHEMA_VERSION` when a reader could be wrong without an error.

## Runtime

One for each pair of addresses, worker and engine.

| Part | Rule |
| --- | --- |
| Worker | Started by the first `open`, ended by the last `close` or by a failed start |
| Engine | One, in memory; the databases are attached to it, read-only |
| Models | One for each address, with the rows already read |
| Count | Number of open knowledge bases |

## States of a knowledge base

| From | Event | To |
| --- | --- | --- |
| | `openKnowledgeBase` | opening |
| opening | every check passes | open |
| opening | a check fails, a download fails, or the time is over | failed: the promise is rejected, nothing stays attached |
| open | `close` | closed: running and later calls get the code `closed` |

## Checks at opening, in order

| Check | Code |
| --- | --- |
| The engine starts within the time limit | `start` |
| `schema_version` is absent, or at most 2 | `newer` |
| The table `chunks` exists and has rows | `empty` |
| `chunks.locator`, `index_state.key` and `chunk_attributes.path` exist | `schema` |
| The keyword index exists and is current | `keyword-index` |
| The vectors have the width of the model | `dimensions` |
| The recorded model is the one given, when there is one | `model` |

The version comes first: a newer release could have renamed the tables of the next checks.

A download that fails gives `start`, with the address and the status in the message. So does a database without the mark of DuckDB, such as the home page that a site answers to a wrong address. A file that DuckDB cannot read, because it was cut, gives `schema`, and one in a newer format of DuckDB gives `newer`.

## Files of a model

The folder holds `model.json`, `tokenizer.json`, `tokenizer_config.json` and the table, in files `table-00000.bin` and following.

| Key of `model.json` | Meaning |
| --- | --- |
| `model` | Identifier, as the database records it: `fastembed:minishlab/potion-multilingual-128M` |
| `dimensions` | Width of a row, in 32-bit floats |
| `rows` | Number of tokens |
| `rowsPerPart` | Rows in each file |
| `access` | `range`: rows by partial request; `part`: a whole file; `whole`: one file, loaded at the start |

## Conformance set, changes

| Change | Why |
| --- | --- |
| Cases recorded with `fields=True` | The SDK always has the built-in fields |
| The case on a missing attribute goes to the refused filters | It is an error in the SDK |
| `attributes` in each `expected.json` | New function |
| `newer` for `newer-schema.duckdb` | New code |
