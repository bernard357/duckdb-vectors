---
description: "duckdb-vectors compared with QMD, LanceDB, Chroma, sqlite-vec, FAISS and DuckDB VSS, criterion by criterion, with sources and dates."
---
# How it compares

Several good projects put search next to an agent, with no service to run. This page compares them on what they do, not on quality: __we have run no head-to-head benchmark__, so nothing here says that one finds better passages than another.

Every statement about another product was read in its own documentation on __22 December 2026__. The [sources](#where-do-these-facts-come-from) are at the end. Products change, so check the point that decides for you.

## How do the engines compare?

| Criterion | `duckdb-vectors` | QMD | LanceDB | Chroma | sqlite-vec | FAISS |
| --- | --- | --- | --- | --- | --- | --- |
| What it is | Python package, command and MCP server, and a read-only TypeScript SDK | Node command, library and MCP server | Embedded database, for Python, TypeScript and Rust | Database: in process, server or cloud | SQLite extension | C++ and Python library |
| Where the index lives | One DuckDB file | One SQLite file | A folder, or object storage | A folder, or a server | Your SQLite file | You decide |
| Reads your documents | Markdown, PDF, HTML, office files, mail, code | Markdown by default, code; other files through processors that you add | No, you give records | No, you give texts | No, you give vectors | No, you give vectors |
| Ranking by meaning and by keyword | Yes, fused with RRF | Yes, fused with RRF, after a model expands the question | Yes, fused with RRF | Chroma Cloud only; locally, text filters | Vectors only | Vectors only |
| Reranking by a model | No | Yes, a local model, on by default | Yes, local or hosted models | Not checked | No | No |
| Metadata filters | Yes, typed | Yes, typed | Yes, SQL conditions | Yes | Yes, metadata columns | Not checked |
| MCP server included | Yes | Yes | None found | A separate package | No | No |
| Approximate index for very large corpora | No | Not checked | Yes | Not checked | None found | Yes |
| Measures retrieval on your questions | Yes, commands included | None found | A guide | Not checked | No | No |

"None found" means that the pages we read do not mention it.

## What is really different here?

Hybrid ranking is not: QMD and LanceDB do it too, and with the same fusion method. Four things are, taken together:

- __One file that holds everything__: text, metadata, vectors, keyword index, and [SQL views](sql-reference) that you can query with any DuckDB client.
- __Tools made for agents__: the MCP server tells the agent [which attributes exist, their types and their values](filters-reference), so that it can build a correct filter.
- __Knowledge management from the agent__: it [groups the documents, writes the labels that you approve](manage-knowledge-with-agent-procedure) and [keeps notes](setup-agent-memory-procedure), with no network. We did not compare this point with the other products.
- __An evaluation workflow in the package__: [write questions, judge passages, compare two settings](evaluate-retrieval-procedure) with confidence intervals.

## When should I pick QMD?

[QMD](https://github.com/tobi/qmd) is the closest neighbour: a local search over Markdown, with a command and an MCP server. It adds two local models that we do not have, one to expand the question and one to rerank the results.

Pick QMD when you search your own notes on a workstation, you live in Node, and you accept about 2 GB of models. Pick `duckdb-vectors` when your documents are PDF or office files, you ship the index inside an image or a web page, you want the agent to label the documents and keep notes, or you need SQL.

## When should I pick LanceDB?

[LanceDB](https://lancedb.com/) is an embedded database on the Lance columnar format. Its hybrid search uses RRF by default, and accepts other rerankers.

Pick LanceDB when the corpus is large, lives on object storage or holds images and video, or when you want to choose a reranker. Pick `duckdb-vectors` when you want the steps around the database too: reading files, cutting them, embedding them, and serving them to an agent.

## When should I pick Chroma?

[Chroma](https://www.trychroma.com/) stores collections of texts, in process, on a server or in its cloud. Its hybrid search belongs to the Search API, available in Chroma Cloud only on the day we read it. Local support is announced.

Pick Chroma when you want one API from a prototype to a hosted service. Pick `duckdb-vectors` when you need keyword ranking with no cloud.

## When should I pick sqlite-vec?

[sqlite-vec](https://github.com/asg017/sqlite-vec) adds vector search to SQLite, wherever SQLite runs. It announces itself as pre-v1, with breaking changes to expect.

Pick sqlite-vec when your application already uses SQLite, or runs in a browser or on a small device. You then write the chunking, the embedding and the fusion with SQLite full-text search. Pick `duckdb-vectors` when you want them done.

## When should I pick FAISS?

[FAISS](https://github.com/facebookresearch/faiss) searches dense vectors, on CPU or GPU, up to billions of them. It stores no text.

Pick FAISS when vector search at a very large scale is the problem, and you own the storage around it. Pick `duckdb-vectors` when the problem is to give passages to an agent.

## When should I pick DuckDB VSS?

The [VSS extension](https://github.com/duckdb/duckdb-vss) adds an approximate HNSW index to DuckDB, and calls itself experimental. It is a component, not a rival: our vectors are in the column type that it indexes. We do not use it, because it [brought nothing at our scale](design-decisions-workbook#why-an-exact-scan-and-no-approximate-index).

Pick VSS when you write your own SQL over a large table of vectors.

## What about the Python RAG packages?

| Package | Version read | What its page says |
| --- | --- | --- |
| [llama-index-vector-stores-duckdb](https://pypi.org/project/llama-index-vector-stores-duckdb/) | 0.8.0 | The LlamaIndex integration. It requires DuckDB below 1.4, and we require 2.0 or later, so the two do not install together. |
| [microrag](https://pypi.org/project/microrag/) | 2.0.1 | A RAG library with hybrid search and RRF. It now stores its data in SQLite snapshots, no longer in DuckDB. |
| [raghilda](https://pypi.org/project/raghilda/) | 0.2.1 | A RAG package from Posit, with DuckDB, ChromaDB or OpenAI as the store. It converts documents with MarkItDown. |

Pick one of them when you already build on its framework, or like its API. `duckdb-vectors` asks you to adopt no framework.

## Where do these facts come from?

Read on 22 December 2026:

- __QMD__: the [README](https://github.com/tobi/qmd/blob/main/README.md).
- __LanceDB__ 0.42.1: the [README](https://github.com/lancedb/lancedb/blob/main/README.md), [hybrid search](https://docs.lancedb.com/search/hybrid-search), [reranking](https://docs.lancedb.com/reranking), [filtering](https://docs.lancedb.com/search/filtering) and the index of its documentation.
- __Chroma__: the [Search API](https://docs.trychroma.com/cloud/search-api/overview), [full-text search](https://docs.trychroma.com/docs/querying-collections/full-text-search), [clients](https://docs.trychroma.com/docs/run-chroma/clients) and [MCP](https://docs.trychroma.com/integrations/frameworks/anthropic-mcp) pages.
- __sqlite-vec__: the [README](https://github.com/asg017/sqlite-vec/blob/main/README.md) and the [vec0](https://alexgarcia.xyz/sqlite-vec/features/vec0.html) and [KNN](https://alexgarcia.xyz/sqlite-vec/features/knn.html) pages.
- __FAISS__: the [README](https://github.com/facebookresearch/faiss/blob/main/README.md).
- __DuckDB VSS__: the [README](https://github.com/duckdb/duckdb-vss/blob/main/README.md).
- __Python packages__: their pages on PyPI.

Something wrong or out of date? [Open an issue](https://github.com/bernard357/duckdb-vectors/issues).

## Next steps

- [Is it for me?](fit-workbook): the decision, without the products.
- [Design decisions](design-decisions-workbook): why we chose this way.
- [What was measured](evidence-workbook): the quality and the speed, and how far to trust them.
- [Evaluate retrieval](evaluate-retrieval-procedure): measure on your own questions, with any engine in mind.
