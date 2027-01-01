---
description: "Turn a folder of documents into one file for RAG, search it from the command line, Python, MCP or TypeScript, and ship it with your agent."
level: beginner
time: 15 minutes
path: All
---

# Package a folder for RAG

You build an agent that knows its job: you have a folder of documents, and the agent should answer from them. Here you turn the folder into one DuckDB file, check that it finds the right passages, then ship the file with your agent. There is no database server to run, and no code to write for the reading, the cutting and the embedding of the documents.

`duckdb-vectors` finds the passages. Your agent, or your framework, writes the answer.

## What do you need?

- Python 3.12, 3.13 or 3.14. On Windows with no Python, take the [installer](windows-offline-tutorial).
- A folder of Markdown, PDF, HTML, Word, Excel, PowerPoint, OpenDocument or text files, mail or code. Sub-folders are included.
- A network for the installation and the first index, which download the package, the embedding model and two DuckDB extensions. With no network, [prepare the machine](setup-air-gapped-procedure) first.

## Step 1: index the folder

::: code-group

```shell [CLI]
$ pip install duckdb-vectors
$ duckdb-vectors index ./docs --database knowledge.duckdb
```

```python [Python]
from duckdb_vectors import VectorStore, index_folder

with VectorStore(db_path="knowledge.duckdb") as store:
    report = index_folder(store, "docs", recursive=True)
    print(report.files, report.chunks)
```

```json [MCP]
{
  "mcpServers": {
    "knowledge": {
      "command": "duckdb-vectors",
      "args": ["mcp", "--index", "/full/path/docs", "--database", "/full/path/knowledge.duckdb"]
    }
  }
}
```

:::

With MCP, the server indexes the folder when your agent starts it, and serves what is ready in the meantime. TypeScript has no tab: it only reads a file that the package built.

Run the same command after a change. Only the passages that changed are embedded again.

## Step 2: ask the questions of your users

::: code-group

```shell [CLI]
$ duckdb-vectors search "how long do we keep invoices?" --database knowledge.duckdb --top-k 5
```

```python [Python]
from duckdb_vectors import VectorStore

with VectorStore(db_path="knowledge.duckdb") as store:
    for hit in store.query("how long do we keep invoices?", top_k=5):
        print(hit.chunk.locator, hit.chunk.text)
```

```text [MCP]
How long do we keep invoices? Search the knowledge server and cite the source.
```

```typescript [TypeScript]
const hits = await kb.search("how long do we keep invoices?", { topK: 5 });
for (const hit of hits) console.log(hit.fragment, hit.chunk.text);
```

:::

Try ten questions that your users really ask. The right passage should be in the first results. If it is not, [find the cause](troubleshoot-retrieval-procedure) before you ship.

The TypeScript lines need the page of the [TypeScript guide](typescript-sdk-guide) around them.

## Step 3: give the passages to your agent

Choose the row of your agent:

| Your agent | How | Page |
| --- | --- | --- |
| A coding agent or a desktop assistant | It starts the MCP server | [Connect a coding agent](coding-agents-guide) |
| LangChain, LangGraph, Strands, Pydantic AI and others | A Python function, or MCP | [Connect a framework](frameworks-guide) |
| Your own Python program | A function that calls `query` | [A generic tool](connect-guide#a-generic-python-tool) |
| A web page or a desktop application | The TypeScript SDK | [Web page or desktop application](typescript-sdk-guide) |

## Step 4: ship the file

Everything is in `knowledge.duckdb`: the text, the metadata, the vectors and the keyword index. Ship it with your agent, together with the embedding model, which turns each question into a vector.

| Where the agent runs | What to do | Page |
| --- | --- | --- |
| A container | Index during the build of the image, and copy the model in it | [Your first agent](containerized-agent-guide) |
| AWS Lambda, Bedrock AgentCore, Kubernetes | The same image, with the settings of the platform | [Lambda](aws-lambda-guide), [AgentCore](aws-bedrock-agentcore-guide), [Kubernetes](agent-sandbox-kubernetes-guide) |
| A small board | Copy the file and the model on it. This is a [preview](https://github.com/bernard357/duckdb-vectors/issues/198): we have not run it on a board yet | |
| A web page | Publish the file and the model as static files | [TypeScript guide](typescript-sdk-guide) |
| A desktop application | Pack the same files in the application | [TypeScript guide](typescript-sdk-guide#put-the-files-on-a-host) |

::: warning Who has the file has the documents
The file holds the full text of your documents, and is not encrypted. In a web page, any visitor can download it. Make [one file for each audience](confidential-content-procedure).
:::

## Next steps

- [Manage knowledge with an agent](manage-knowledge-with-agent-procedure): group and label the documents, then filter on the labels.
- [Give a memory to an agent](setup-agent-memory-procedure): notes that the agent keeps. In a container, run one instance with a persistent volume, since a DuckDB file has one writer at a time.
- [Refresh and retire documents](refresh-documents-procedure): keep the file up to date.
- [Run in production](production-workbook): processes, memory, upgrades.
