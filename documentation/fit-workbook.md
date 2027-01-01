---
description: "Decide in a few minutes whether a search index in one DuckDB file fits your use case, and when to choose something else."
---
# Is it for me?

`duckdb-vectors` gives an agent hybrid search over your documents, from one DuckDB file and with no service to run. This page helps you say yes or no. To choose between products, read [How it compares](comparison-workbook).

## Which situation is yours?

- __You have years of documents, and a coding agent.__ You want answers with their source, from an index that stays on your machine. [Search your own files](manage-knowledge-with-agent-procedure).
- __You inherit an old system.__ You want to explore the code with its specifications and mails, name its parts, and keep what you learn. [Understand a legacy system](index-code-base-procedure).
- __You build an agent for one job.__ You want to pack your documents with it, in a container or on a small board ([preview](https://github.com/bernard357/duckdb-vectors/issues/198)), with no database server. [Build an agent that knows its job](package-folder-for-rag-procedure).
- __You publish documents.__ You want a static site that answers in the browser of the visitor. Search works today, the agent is a [preview](https://github.com/bernard357/duckdb-vectors/issues/199). [Put an agent in a web page](typescript-sdk-guide).

![Four use cases, each with one DuckDB file. Search your own files: a coding agent and your documents, on your laptop. Understand a legacy system: a coding agent with code, specifications and mails, on your laptop or in a closed network. Build an agent that knows its job: your agent and your documents, in a container or on a small board (preview). Put an agent in a web page: a search in your documents, in the browser of the visitor, with the agent in preview.](media/use-cases.excalidraw.png)

## When does it fit?

Say yes when most of these lines describe your case:

- The corpus counts thousands to tens of thousands of passages. One page gives a few passages, so this covers most document collections of a team or a product.
- The documents change at each release, each day or each hour, and not each second.
- One agent, or a few agents on one machine, search the corpus. Or each replica of the agent carries its own copy.
- Questions mix plain language with exact terms, such as acronyms, product codes and error numbers.
- You want to ship the knowledge with the agent, or to work with no network.

## When should I choose something else?

Say no when one of these lines describes your case:

| Your case | Why it does not fit |
| --- | --- |
| Millions of passages | Every search reads all the vectors. We measured up to 100,000 passages, at about 105 ms per search. |
| Many writers, or writes all day long | A DuckDB file has one writer at a time. |
| A search service for many clients over the network | The HTTP server accepts local connections only, and has no authentication. |
| Different rights for different users in one index | There are no access rights inside a file. Make one file per audience, or choose a database that has them. |
| Less than 1 GB of memory for the process | The default model needs about 1 GB on Linux. A cloud model avoids it. |
| Complete answers rather than passages | The package stops at retrieval. Your agent or your framework writes the answer. |

## When is a network vector database the better fit?

When you need what a server gives: elastic scale, many writers, tenants with their own rights, high concurrency. Then its network round trip is a fair price.

Below that scale, the server is machinery that you deploy, secure, monitor and pay for around a function call. A search takes about 26 ms over 1,000 passages, inside the process of your agent. The [performance workbook](performance-workbook#how-does-query-time-grow-with-the-corpus) shows how the time grows.

## What do I commit to?

Little, and you can leave:

- __One Python package__, for Python 3.12 to 3.14, under the MIT license. It brings the command line and the MCP server. On Windows, one installer with no Python and no network. To read the file in a web page or a desktop application, an npm package that needs no Python there.
- __One file.__ It is an ordinary DuckDB file: text, metadata, vectors and SQL views. Any DuckDB client reads it, so you can take your data out.
- __A young project.__ It is published as beta, and maintained by one person. Pin the version that you tested.

## How do I check in an hour?

1. [Try it in 5 minutes](quickstart-tutorial), or [on Windows, offline](windows-offline-tutorial).
2. Index a folder of your own, and ask ten questions that your users really ask.
3. If the right passage is missing, [the troubleshooting procedure](troubleshoot-retrieval-procedure) finds the cause.
4. Before production, read [Run in production](production-workbook).

## Next steps

- [How it compares](comparison-workbook): six engines, criterion by criterion.
- [Design decisions](design-decisions-workbook): each choice, its evidence, and when it is wrong.
- [Run in production](production-workbook): threads, replicas, memory, network and security.
- [Performance workbook](performance-workbook): the measurements.
