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

Five agent skills are in the folder [`skills/`](https://github.com/bernard357/duckdb-vectors/tree/main/skills) of the repository:

| Skill | What it does | Needs |
| --- | --- | --- |
| `duckdb-vectors` | Searches, reads, counts, indexes, groups and labels your documents, with the [MCP tools](mcp-reference) or the command line | `uvx`. No install |
| `transcode-to-markdown` | Turns Word, PowerPoint and OpenDocument files into Markdown | `uvx`, and LibreOffice for OpenDocument files |
| `annotate-duckdb-vectors` | Proposes metadata, topics or concepts for your pages, and prepares the variants to compare | A person to review the proposals |
| `evaluate-duckdb-vectors` | Measures whether a change improves the search | Test questions |
| `memory-duckdb-vectors` | Keeps decisions, corrections and causes of failures as notes during the work, without being asked. Tidies the notes when you ask for it in plain words, and lists the files that changed. The prompts `remember_session` and `tidy_memory` do it when you start them | The [memory tools](mcp-reference) with permission to write, in a release later than v261227 |

With a release later than v261230, the MCP server asks an agent to keep decisions by itself, so `memory-duckdb-vectors` is [optional](setup-agent-memory-procedure#step-4-let-it-keep-notes-by-itself).

### Installation

Start with the tool that you have. `duckdb-vectors` needs neither of them, and many systems package an older version:

| You have | Use | You get |
| --- | --- | --- |
| `gh` 2.90.0 or later (`gh --version`) | `gh skill`, a preview command of GitHub | The latest release |
| Node 22.20 or later (`node --version`) | `npx skills` | The branch `main`, which can be ahead of the release |
| neither | A copy by hand | The release that you download |

With `gh`, one skill or all of them, in the current project:

```shell
$ gh skill install bernard357/duckdb-vectors duckdb-vectors --agent claude-code
$ gh skill install bernard357/duckdb-vectors --all --agent claude-code
```

With `npx`. Keep `/skills` at the end of the name: without it, the command also finds the skills that we use to develop the project:

```shell
$ npx skills add bernard357/duckdb-vectors/skills --skill duckdb-vectors --agent claude-code
$ npx skills add bernard357/duckdb-vectors/skills --skill '*' --agent claude-code
```

A skill from `main` can name a tool that your package does not have yet. `npx skills` also sends anonymous telemetry, unless you set `DISABLE_TELEMETRY=1`.

By hand: download the source code of the [latest release](https://github.com/bernard357/duckdb-vectors/releases/latest), and copy the folder of the skill from `skills/` to the folder of your agent, below.

Read a skill before you use it: your agent follows what it says. The scripts of `annotate-duckdb-vectors` and `evaluate-duckdb-vectors` import the Python package, which these commands do not install. The skills run them with `uv run --with duckdb-vectors python`.

### Folder of each agent

Always give `--agent`: in a script, `gh skill` installs for GitHub Copilot when it is missing.

| Agent | `--agent` | Folder in a project, with `gh` | With `npx` |
| --- | --- | --- | --- |
| Claude Code | `claude-code` | `.claude/skills` | `.claude/skills` |
| Cursor | `cursor` | `.agents/skills` | `.agents/skills` |
| VS Code with GitHub Copilot | `github-copilot` | `.agents/skills` | `.agents/skills` |
| Codex | `codex` | `.agents/skills` | `.agents/skills` |
| OpenCode | `opencode` | `.agents/skills` | `.agents/skills` |
| Kilo Code | `kilo` | `.kilocode/skills` | `.agents/skills` |
| Kiro | `kiro-cli` | `.kiro/skills` | `.agents/skills` |

Claude Desktop is not in the list of `gh skill`. To have a skill in all your projects, add `--scope user` with `gh`, or `--global` with `npx`.

### Update, pin and remove

| | `gh` | `npx` | By hand |
| --- | --- | --- | --- |
| Update | `gh skill update --all` | `npx skills update` | Copy the folder again |
| Stay on a release | Add `--pin` and the tag. `update` then leaves the skill alone | Give the address of the folder in the release, `https://github.com/bernard357/duckdb-vectors/tree/<tag>/skills`. `update` stays on this tag | Nothing to do |
| Remove | Delete the folder of the skill | `npx skills remove <skill>` | Delete the folder of the skill |

Update the package and the skills together, since the skills name the tools of the package. No update follows a skill that has a new name: the [upgrade notes](upgrade-reference#agent-skills) list them.

### Other pages

[Let an agent pick its skills](setup-skills-search-procedure) shows how to search a large set of them. [Give a memory to an agent](setup-agent-memory-procedure#step-4-let-it-keep-notes-by-itself) shows how to install the skill of the memory.

## See also

- [MCP reference](mcp-reference): the tools that the server exposes.
- [Communication kit](communication-kit): pitches, facts and badges for people.
