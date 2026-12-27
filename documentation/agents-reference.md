---
description: "The files an agent, an agentic IDE or a registry can read to find and adopt duckdb-vectors."
---
# Agents

What an agent, an agentic IDE or a registry can read to find and adopt `duckdb-vectors` without a human in the loop. This page lists the files that the project serves for that purpose.

## Discovery files

Two discovery conventions are already served from the project itself, so most venues can point at them rather than restate the content:

- __`llms.txt`__ — a curated, Markdown index for LLMs at the root of the documentation endpoint: [llms.txt](https://bernard357.github.io/duckdb-vectors/llms.txt). The convention, proposed by Jeremy Howard in 2024, is an H1 project name, a one-line blockquote summary, then H2 sections of annotated Markdown links; it curates rather than dumps, and it does not control crawling. See [llmstxt.org](https://llmstxt.org/). We ship `llms.txt` only — `llms-full.txt` is deliberately out of scope.
- __`AGENTS.md`__ — an agent-facing Markdown file sitting repository top-level: [AGENTS.md](https://github.com/bernard357/duckdb-vectors/blob/main/AGENTS.md), that can be used jointly by crawling agents and by agentic IDEs. It is the agreed "README for agents" standard that most coding agents now read. See [agents.md](https://agents.md/).

- __`server.json`__ — the entry of the project in the [MCP registry](https://registry.modelcontextprotocol.io): the package name on PyPI, the `uvx` runtime hint, the stdio transport, the `mcp` argument, and the `DUCKDB_VECTORS_DATABASE` variable that the server opens read-only. The file is at the root of the repository: [server.json](https://github.com/bernard357/duckdb-vectors/blob/main/server.json).

## Skills

Six agent skills are in the folder [`skills/`](https://github.com/bernard357/duckdb-vectors/tree/main/skills) of the repository:

| Skill | What it does | Needs |
| --- | --- | --- |
| `search-duckdb-vectors` | Searches a knowledge base to answer a question from your documents | `uvx`. No install |
| `transcode-to-markdown` | Turns Word, PowerPoint and OpenDocument files into Markdown | `uvx`, and LibreOffice for OpenDocument files |
| `annotate-duckdb-vectors` | Proposes metadata, topics or concepts for your pages, and prepares the variants to compare | A person to review the proposals |
| `evaluate-duckdb-vectors` | Measures whether a change improves the search | Test questions |
| `remember-duckdb-vectors` | Keeps decisions, corrections and causes of failures as notes during the work, without being asked. The prompt `remember_session` does it at the end of a session, when you start it | The [memory tools](mcp-reference) with permission to write, in a release later than v261227 |
| `curate-memory-duckdb-vectors` | Tidies the notes when you ask for it in plain words, and lists the files that changed. The prompt `tidy_memory` does the same repairs, when you start it | The same |

Copy the folder of a skill to where your agent reads its skills. [Let an agent pick its skills](setup-skills-search-procedure) shows how to search a large set of them. [Give a memory to an agent](setup-agent-memory-procedure#step-4-let-it-keep-notes-by-itself) shows how to install the two skills of the memory.

## See also

- [MCP reference](mcp-reference): the tools that the server exposes.
- [Communication kit](communication-kit): pitches, facts and badges for people.
