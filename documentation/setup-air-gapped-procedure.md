---
description: "Install and use duckdb-vectors on a machine with no network: what works offline, what to bring in first, and how to check it."
level: advanced
time: 30 minutes
path: All
---

# Prepare an air-gapped machine

On a machine with no network, `duckdb-vectors` indexes, searches, groups documents and keeps notes. It needs a few files that a connected machine downloads at the first use. Here you gather them, carry them over, and check that nothing is missing.

On Windows, you have nothing to gather: the [installer](windows-offline-tutorial) carries everything, and [Set up Windows machines, offline](setup-windows-offline-procedure) has the rest. This page is for macOS and Linux.

## What works with no network?

| Task | With no network |
| --- | --- |
| Index documents and code, scanned pages included | Yes, once the files of step 1 are there |
| Search, filter, read, count | Yes |
| Group documents, write approved labels | Yes |
| Write and find [notes](setup-agent-memory-procedure) | Yes |
| `annotate` without contexts: headings, notes, topics, concepts | Yes, with `--no-context` |
| Contexts written by a model, questions, judgments | With a model on your network or your machine: set `annotation.openai_base_url` to its address |
| Amazon Bedrock models | No |

The agent is a separate matter. It reads the passages, so they go where its own language model runs. For a system that is closed from end to end, that model must be on the machine or on your closed network too.

## What do you need?

- A connected machine with the __same system, processor and version of Python__ as the closed one. The packages and the extensions are compiled for each of them.
- About 700 MB on the medium that you carry: 140 MB of packages, 500 MB for the default model, 21 MB of extensions.

## Step 1: gather the files

On the connected machine, in an empty folder:

```shell
$ mkdir -p bundle/sample
$ python3 -m venv online && source online/bin/activate
$ pip download --dest bundle/wheels duckdb-vectors
$ pip install duckdb-vectors
$ duckdb-vectors fetch-models local --to bundle/models
```

`local` is the default model. Name another one of the [embedders reference](embedders-reference) if you use it.

DuckDB downloads two extensions at the first index, `fts` for the keyword search and `markdown` for the pages. Index one small page to get them, then copy them:

```shell
$ echo "# Sample" > bundle/sample/page.md
$ DUCKDB_VECTORS_MODELS_FOLDER=bundle/models duckdb-vectors index bundle/sample --database sample.duckdb
$ cp -R ~/.duckdb/extensions bundle/extensions
```

If your agent uses the [skills](agents-reference#skills) of the project, take them too, with `gh` 2.90.0 or later:

```shell
$ gh skill install bernard357/duckdb-vectors --all --dir bundle/skills
```

Without it, download the source code of the [latest release](https://github.com/bernard357/duckdb-vectors/releases/latest), and copy its folder `skills` to `bundle/skills`.

To cut other languages than Python, C, C++, Fortran and Ada by function, add their [grammars](chunkers-reference#code-ingestion) to `pip download`.

## Step 2: install on the closed machine

Carry the folder `bundle` over, then:

```shell
$ python3 -m venv .venv && source .venv/bin/activate
$ pip install --no-index --find-links bundle/wheels duckdb-vectors
$ mkdir -p ~/.duckdb/extensions
$ cp -R bundle/extensions/. ~/.duckdb/extensions/
```

If you took the skills, copy them to the [folder of your agent](agents-reference#folder-of-each-agent), in your project. The closed machine needs no other tool for it. For Claude Code:

```shell
$ mkdir -p .claude/skills
$ cp -R bundle/skills/. .claude/skills/
```

DuckDB looks for its extensions in the home folder of the user who runs the command, under the exact version of DuckDB and the system. Do it for each user, and again when an upgrade brings another version of DuckDB.

## Step 3: say that there is no network

Put the models in a folder that stays, and name it in the manifest of each knowledge base:

```yaml
pages: docs
embeddings:
  model: local:minishlab/potion-multilingual-128M
  models_folder: /opt/duckdb-vectors/models
  offline: true
```

With `offline`, nothing is downloaded: a missing model stops the command at once, with the name of the file, instead of waiting for a network that is not there. The variables `DUCKDB_VECTORS_MODELS_FOLDER` and `DUCKDB_VECTORS_OFFLINE=true` do the same for all the knowledge bases of a user.

## Step 4: check the machine

```shell
$ duckdb-vectors index
$ duckdb-vectors search "a question about your documents" --top-k 3
$ duckdb-vectors doctor
```

In the table of `doctor`, `extensions` must say `fts, markdown`, and `embedder` must say that the model files are present.

| Message | What is missing |
| --- | --- |
| `the DuckDB extension 'markdown' is missing`, or `'fts'` | The extensions of step 2, or they are for another version of DuckDB or another system |
| A model absent from the folder | The model of step 1, or the path of `models_folder` |
| `No matching distribution found` | The packages were gathered with another version of Python or another system |

We checked these steps on 28 December 2026, on macOS with an Apple processor and Python 3.12, with the network blocked and a scanned PDF among the documents. They were not run on Linux.

## Can I index elsewhere, and only search here?

Yes, and it is simpler. A finished file needs no extension to be searched. Build it on the connected machine, then carry the packages, the model and the file. You need the extensions as soon as you index, or let an agent write notes, on the closed machine.

## Next steps

- [Manage knowledge with an agent](manage-knowledge-with-agent-procedure): search your own files, and label them.
- [Index a code base](index-code-base-procedure): understand a legacy system.
- [Package a folder for RAG](package-folder-for-rag-procedure): build an agent that knows its job.
- [Give a memory to an agent](setup-agent-memory-procedure): notes that stay on the machine.
- [What leaves the machine?](production-workbook#what-leaves-the-machine): what the package can send, and how to stop it.
