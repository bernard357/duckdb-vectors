---
description: "From a folder to tagged retrieval without leaving your agent: collect documents, group them, approve labels and filter on them, through MCP."
level: intermediate
time: 30 minutes
path: MCP
---

# Manage knowledge with an agent

Your agent can do more than search. With the MCP server, it indexes a folder, tells you what is in it, groups the documents that look alike, writes the labels that you approve, and then searches in a part of the knowledge base only. You stay in the conversation, and you decide the labels.

The tools need no network, and no other language model than the one of your agent. To work on a closed machine, [prepare it](setup-air-gapped-procedure) first.

## What do you need?

- `duckdb-vectors` installed on your machine, and an agent that speaks MCP.
- A folder of documents, under version control if possible, so that you can review and undo the labels.

## Step 1: allow the agent to write labels

Save this manifest as `.duckdb-vectors.yaml`, at the root of your project. Here the documents are in the folder `docs`:

```yaml
title: Product documents
description: Policies, runbooks and design notes of the product team.
pages: docs
mcp:
  write: true
```

The agent chooses this knowledge base from its title and its description, so write them for it. Without `mcp.write`, the agent can group the documents and propose labels, but writes none.

## Step 2: connect the agent

Save this as `.mcp.json` in your project folder, for Claude Code. For another agent, [only the file and the shape of the entry change](coding-agents-guide#step-2):

```json
{
  "mcpServers": {
    "knowledge": {
      "command": "duckdb-vectors",
      "args": ["--manifest", "/full/path/project/.duckdb-vectors.yaml", "mcp"]
    }
  }
}
```

## Step 3: collect the documents

Copy your documents in the folder, then ask:

> Index the knowledge base, and tell me what it covers.

The agent calls `index`, which works in the background, then `describe_database` until the job ends. It answers with the number of documents, the largest folders and the main topics. Do the same after each change of the folder: only what changed is embedded again.

## Step 4: map the documents

> Give me a map of these documents, with a name for each group.

The agent calls `cluster_documents`, which saves a draft of groups, then `describe_clusters`, which gives the words, the headings and the typical passages of each group. The names come from the agent. A draft changes neither the documents nor the search.

Ask for `facets` to find the subjects that come back in many documents, and for `revisions` to find the versions of a same document. [Group similar documents](document-clustering-workbook) compares the three kinds.

## Step 5: approve the labels

Start the prompt `organise_knowledge_base`, or say it:

> Propose a label for each group. Wait for my approval before you write.

Read the table that it shows. Rename, merge or refuse, then approve. The agent adds the new names to the vocabulary with `update_vocabulary`, and gives them to the documents with `assign_labels`. Ask for a `dry_run` first to see which documents would change.

Your approval is a rule that the agent follows, not a lock. The labels go to small files beside your documents, never in the documents, so review them with `git diff`.

Then ask the agent to index again: filters see the new labels after that.

## Step 6: search with the labels

> In the runbooks only, how do we restart the billing service? Cite the source.

The agent finds the attributes with `describe_attributes`, then calls `search` with a filter:

```json
{"query": "restart the billing service", "filters": {"topics": {"eq": "Runbooks"}}}
```

It can also count and list, which a search cannot do: "how many runbooks have no owner?" uses `count_documents` with the same kind of filter. The [filters reference](filters-reference) has all the operators.

## Can I do the same from a shell or a program?

In part. The command line groups documents with [`cluster`](cli-reference#cluster) and writes contexts and tags with [`annotate`](cli-reference#annotate), and Python filters with `query(filter=...)`. Labels approved one by one go through the MCP tools only. The [table of the surfaces](connect-guide#what-can-each-surface-do) says who does what.

## Next steps

- [Index a code base](index-code-base-procedure): the same tools, on source files.
- [Give a memory to an agent](setup-agent-memory-procedure): let it also keep what it learns.
- [Refresh and retire documents](refresh-documents-procedure): when documents change or leave.
- [MCP](mcp-reference): every tool, with its arguments and its result.
