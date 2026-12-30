---
description: "Index a repository, old or new, with no network: which files are read, how functions are cut, and how an agent explores the code."
level: intermediate
time: 15 minutes
path: MCP or CLI
---

# Index a code base

You have to understand a code base that is large, old, or on a machine with no network. Here you index the repository, search it by meaning and by exact name, and let an agent explore it with the documents that go with it.

A search by meaning finds the function whose name you do not know. For the exact uses of a known name, `grep` and your editor remain better.

## What do you need?

- `duckdb-vectors` installed. On a closed machine, [prepare it](setup-air-gapped-procedure) first.
- A copy of the repository on a local disk.

## Step 1: check the languages

Five languages are cut by function, method and class with no other package: Python, C, C++, Fortran and Ada. For Rust, Go, Java, Kotlin, Swift, Ruby, TypeScript and MATLAB, add the grammar:

```shell
$ pip install tree-sitter-java tree-sitter-typescript
```

The [chunkers reference](chunkers-reference#code-ingestion) has the suffixes and the packages. A language with no grammar is still indexed, as text cut on blank lines, so a function can be split in two.

## Step 2: choose the files

`index` reads the code, the configuration files and the documents of the folder. It leaves out what `.gitignore` names, vendored folders, lock files, secrets, binary files and files over 5 MB. To change that, write a manifest at the root of the repository:

```yaml
title: Billing service
description: Source code and design notes of the billing service.
pages: .
indexing:
  include: ["vendor/"]
  max_file_bytes: 10485760
```

`include` brings back a folder that the shipped list leaves out. Name the folder itself: a pattern for a part of it, such as `vendor/our-fork/`, is not enough. Folders whose name starts with a dot, such as `.github/`, are left out too: add `".github/"` to `include` to search your workflows. The [settings](settings-reference#files-indexed) give the order of the rules, and the list to change when your sources have other suffixes.

## Step 3: index the repository

```shell
$ duckdb-vectors index
$ duckdb-vectors status
```

Read `skipped` in the report: it counts the files left out for each reason, and `skipped_files` names them, except those left out for their dot, counted as `hidden`. Add `.duckdb-vectors/` and `*.duckdb` to `.gitignore`.

As an example, the source of this project, 119 files, gives 3,029 passages.

## Step 4: search by meaning, then by symbol

```shell
$ duckdb-vectors search "where do we wait for the database lock" --top-k 5
```

Each result has the file, and the function in `metadata.symbol`, such as `Memory/_writing`. Read the passage and what surrounds it with `duckdb-vectors get`, and its fragment.

To list symbols by name, use SQL:

```shell
$ duckdb-vectors sql "SELECT json_extract_string(metadata, '$.symbol') AS symbol, locator FROM kb_chunks WHERE json_extract_string(metadata, '$.symbol') LIKE '%lock%'"
```

## Step 5: explore with an agent

Connect your [coding agent](coding-agents-guide) with the manifest, then ask what you would ask a colleague:

- "Which parts of the code compute the invoice total? Cite the files."
- "Map this repository: group the files, and name each group."
- "Where is this rule of the design notes applied in the code?"
- "Which files look like versions of the same module?"

The agent searches, then reads the lines around a passage with `read_document`. For the maps and the versions, it uses `cluster_documents`, as in [Manage knowledge with an agent](manage-knowledge-with-agent-procedure).

## What does it not do?

- __It does not build a call graph.__ It finds passages that look like your question, not all the callers of a function.
- __It does not follow your edits.__ Index again after a change, by hand or from the agent.
- __A small embedding model knows some languages better than others.__ Try ten questions on your own code before you rely on it.

## Next steps

- [Manage knowledge with an agent](manage-knowledge-with-agent-procedure): label the parts of the repository, and filter on them.
- [Give a memory to an agent](setup-agent-memory-procedure): keep what was understood on the way.
- [Refresh and retire documents](refresh-documents-procedure): index at each merge, or on a schedule.
