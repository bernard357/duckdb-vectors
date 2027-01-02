# Implementation Plan: Write notes from TypeScript on Node

**Branch**: `main` (no branch created for features) | **Date**: 2027-01-02 | **Spec**: [spec.md](spec.md)

## Summary

An entry `duckdb-vectors/node` gives six functions with the names, arguments and answers of the MCP tools, and `index_notes` for the notes that a person changed. The queries of the web SDK run on a native connection through the interface `Database`. The writing of notes is a port of `notes.py`, `edits.py` and `memory.py`.

## Technical Context

**Language/Version**: Python 3.12+, TypeScript on Node 22.18+

**Primary Dependencies**: `@duckdb/node-api` and `yaml`, as optional peer dependencies of the npm package

**Testing**: pytest and `node --test`, with the `hashing` embedder. Scripts of both languages for the proofs

**Constraints**: the web SDK installs and loads nothing more

## Constitution Check

| Principle | Result |
| --- | --- |
| I. Frugal and embeddable | Two optional dependencies, for Node only. Justified in the commit body |
| III. House conventions | No syntax that needs a transformation. `typescript/` is no longer read-only: principle III is amended, in version 1.5.0 |
| IV. Verification gate | The conformance set covers writes |
| V. Releases | The commit body gives the order of upgrade: Python first |

## Project Structure

```text
src/duckdb_vectors/locks.py        both locks
src/duckdb_vectors/store.py        the folder of notes in index_state
typescript/src/node/
├── index.ts       the entry: openMemoryBase, fetchModel
├── manifest.ts    places, permission, environment
├── native.ts      the database, its lock, the extension fts
├── model.ts       a static model from the folder of Python
├── schema.ts      the tables, written by scripts/make_node_schema.py
├── base.ts        the settings, the model, a database open for one call
├── files.ts       paths and files as Python handles them
├── python.ts      texts, numbers and JSON as Python writes them
├── yaml.ts        values of Python, and the change of one block
├── notes.ts       rules, files, id and version of a note
├── rows.ts        rows, attributes, state, keyword index, empty database
├── memory.ts      recall, remember, refresh
└── tools.ts       describe_database, search, list_chunks, read_document
scripts/make_conformance_set.py    calls that write, with what Python answers and leaves
scripts/memory_peer.py             the MCP tools for the tests of typescript/
```
