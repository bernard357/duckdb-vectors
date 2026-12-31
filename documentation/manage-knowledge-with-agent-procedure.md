---
description: "From a folder to tagged retrieval without leaving your agent: file documents, index, explore, approve labels and filter on them, through MCP."
level: intermediate
time: 30 minutes
path: MCP
---

# Manage knowledge with an agent

Your agent can do more than search. With the MCP server, it indexes a folder, tells you what is in it, groups the documents that look alike, writes the labels that you approve, and then searches in a part of the knowledge base only. You decide the labels, or you delegate this decision and read the report.

The steps are those of the [cycle of a knowledge base](build-knowledge-base-procedure#go-through-the-loop): file, index, evaluate, explore, structure, annotate, then index again.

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

## Step 3: file the documents, and index

Copy your documents in the folder, then ask:

> Index the knowledge base, and tell me what it covers.

The agent calls `index`, which works in the background, then `describe_database` until the job ends. It answers with the number of documents, the largest folders and the main topics. Do the same after each change of the folder: only what changed is embedded again.

## Step 4: write the questions

Do it before you see any proposal of label, so that the labels are not made for the questions:

> Here are ten questions that my team asks. Search each one, and tell me which ones have no good answer.

This first list tells you where the labels must help. To measure with numbers, the skill `evaluate-duckdb-vectors` leads the agent through the [evaluation](evaluate-retrieval-procedure), on the command line.

## Step 5: explore the corpus

> Give me a map of these documents, with a name for each group.

The agent calls `cluster_chunks`, which groups similar passages and saves a draft of the groups, then `describe_clusters`, which gives the words, the headings and the typical passages of each group. The names come from the agent. A draft changes neither the documents nor the search.

A document with several subjects is in several groups. `describe_database` also gives the `profile` of the corpus: its formats, the copies, and the pages with no heading. You can see the same groups with `dv explore`: [Explore a corpus](document-clustering-workbook) says how to read them.

## Step 6: approve the labels, or delegate

Start the prompt `organise_knowledge_base`, or say it:

> Propose a label for each group. Wait for my approval before you write.

The agent asks once, for all its proposals together. Rename, merge or refuse, then approve. The agent adds the new names to the vocabulary with `update_vocabulary`, and gives them to the documents with `assign_labels`. It previews each label with `dry_run` first, then writes with the same arguments.

If you do not want to be asked, say it in your request:

> Organise this knowledge base, and do not wait for me. Report what you did.

The agent then writes without waiting, and reports the names that it added, the labels with their number of sections, and how to undo them. Your request does not cover commands that call a paid model: the agent skips them, and says so.

An approval is a rule that the agent follows, not a lock: only `mcp.write` allows or forbids it to write. The labels go to small files beside your documents, never in the documents, so review them with `git diff`.

Then ask the agent to index again: filters see the new labels after that.

## Step 7: search with the labels

> In the runbooks only, how do we restart the billing service? Cite the source.

The agent finds the attributes with `describe_attributes`, then calls `search` with a filter:

```json
{"query": "restart the billing service", "filters": {"topics": {"eq": "Runbooks"}}}
```

It can also count and list, which a search cannot do: "how many runbooks have no owner?" uses `count_documents` with the same kind of filter. The [filters reference](filters-reference) has all the operators.

## Can I do the same from a shell or a program?

Yes. The command line shows the same groups with [`explore`](cli-reference#explore), and gives the same labels with [`assign-labels`](cli-reference#assign-labels). It also measures, and lists the [gaps](cli-reference#gaps) that remain. In Python, the functions have the names of the tools. The [table of the surfaces](connect-guide#what-can-each-surface-do) says who does what.

## Next steps

- [Index a code base](index-code-base-procedure): the same tools, on source files.
- [Give a memory to an agent](setup-agent-memory-procedure): let it also keep what it learns.
- [Refresh and retire documents](refresh-documents-procedure): when documents change or leave.
- [MCP](mcp-reference): every tool, with its arguments and its result.
