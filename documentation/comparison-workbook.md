---
description: "duckdb-vectors compared use case by use case, then with QMD, LanceDB, Chroma, sqlite-vec, FAISS and DuckDB VSS, criterion by criterion, with sources and dates."
---
# How it compares

Several good projects put search next to an agent, with no service to run. This page compares them on what they do, not on quality: __we have run no head-to-head benchmark__, so nothing here says that one finds better passages than another.

Every statement about another product was read in its own documentation, on __1 January 2027__ for the use cases and on __22 December 2026__ for the engines. The [sources](#where-do-these-facts-come-from) are at the end. Products change, so check the point that decides for you.

## What else can search my own files?

| Product | What it is | Pick it when |
| --- | --- | --- |
| [AnythingLLM](https://github.com/Mintplex-Labs/anything-llm) | A complete application to chat with documents, on the desktop or in Docker, with its own agents, several users and a choice of vector databases | You want a chat application with its screens, or accounts for a team |
| [Khoj](https://github.com/khoj-ai/khoj) | A personal AI application that you host, over Markdown, PDF, Word, Notion and more. With `pip`, it needs PostgreSQL. Its page says that it is in maintenance mode | You already use it, or you work from Obsidian or Emacs |
| [QMD](https://github.com/tobi/qmd) | A local search engine for notes, with a command and an MCP server | See [below](#when-should-i-pick-qmd) |

Pick `duckdb-vectors` when you already have an agent, and want to give it your documents with no application to host.

## What else helps to understand a legacy system?

| Product | What it is | Pick it when |
| --- | --- | --- |
| [GitNexus](https://github.com/abhigyanpatwari/GitNexus) | A graph of symbols, calls and execution flows, for agents through MCP. It indexes locally, with no language model. Its license forbids commercial use, unless you buy another one | You ask what calls a function, or what a change can break |
| [Serena](https://github.com/oraios/serena) | Tools to find, edit and refactor code by symbol, through MCP. It uses language servers for more than 40 languages, or a paid JetBrains plugin | Your agent changes the code, in a project that a language server can read |

`duckdb-vectors` has no call graph, and edits no code. Pick it when the knowledge is also outside the code, in specifications, scanned pages and mails, or when you want to label the parts and keep notes. It can work next to one of the two.

## What else gives an agent its knowledge and its memory?

| Product | What it is | Pick it when |
| --- | --- | --- |
| [OpenClaw](https://github.com/openclaw/openclaw) | A personal assistant that runs on your computer and answers in your chat channels. Its memory is made of Markdown files | You want a complete assistant |
| [Hermes](https://github.com/NousResearch/hermes-agent) | An agent for the terminal, the desktop and chat channels, which keeps a memory and writes its own skills | You want a complete agent that learns from its sessions |
| [mem0](https://github.com/mem0ai/mem0) | A memory layer, as a library, a server or a cloud service. A language model extracts the facts from the conversations | You build an application that remembers each of its users |

OpenClaw and Hermes are agents, and `duckdb-vectors` is not: it is the knowledge that you give to one. Pick it when your documents matter more than past conversations, and when you want to pack them with the agent. Its [notes](setup-agent-memory-procedure) are written by the agent, with no call to another model.

## What else puts an agent in a web page?

| Product | What it is | Pick it when |
| --- | --- | --- |
| [Transformers.js](https://github.com/huggingface/transformers.js) | A library that runs many kinds of models in the browser, on the processor or with WebGPU: embeddings, text generation, images, sound | You need a model in the page, and write the rest |
| [WebLLM](https://github.com/mlc-ai/web-llm) | An engine for language models in the browser, with WebGPU and the interface of OpenAI | You need a chat in the page, with no server |

Both run models, and `duckdb-vectors` finds passages: they complete each other. Today our SDK only searches, and the agent in the page is a [preview](https://github.com/bernard357/duckdb-vectors/issues/199).

## How do the engines compare?

| Criterion | `duckdb-vectors` | QMD | LanceDB | Chroma | sqlite-vec | FAISS |
| --- | --- | --- | --- | --- | --- | --- |
| What it is | Python package, command and MCP server, and a TypeScript SDK that searches in a web page and keeps notes in Node | Node command, library and MCP server | Embedded database, for Python, TypeScript and Rust | Database: in process, server or cloud | SQLite extension | C++ and Python library |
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

Read on 1 January 2027, for the use cases:

- The README of [AnythingLLM](https://github.com/Mintplex-Labs/anything-llm/blob/master/README.md), [Khoj](https://github.com/khoj-ai/khoj/blob/master/README.md), [QMD](https://github.com/tobi/qmd/blob/main/README.md), [GitNexus](https://github.com/abhigyanpatwari/GitNexus/blob/main/README.md), [Serena](https://github.com/oraios/serena/blob/main/README.md), [OpenClaw](https://github.com/openclaw/openclaw/blob/main/README.md), [Hermes](https://github.com/NousResearch/hermes-agent/blob/main/README.md), [mem0](https://github.com/mem0ai/mem0/blob/main/README.md), [Transformers.js](https://github.com/huggingface/transformers.js/blob/main/README.md) and [WebLLM](https://github.com/mlc-ai/web-llm/blob/main/README.md).
- __OpenClaw__: its page on [memory](https://docs.openclaw.ai/concepts/memory).

Read on 22 December 2026, for the engines:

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
