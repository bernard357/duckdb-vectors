---
description: "Give Claude Code, Claude Desktop, Cursor, VS Code Copilot, Codex, Kilo Code, Kiro or OpenCode a local knowledge base, online or offline."
level: beginner
time: 5 minutes
path: MCP
---

# Connect a coding agent

Make a folder of your documents searchable from your coding agent, with the source of each answer. Every agent on this page is an MCP client: it starts `duckdb-vectors mcp` on your machine and calls its tools. Only the name of the file and the shape of the entry change.

The index is one DuckDB file on your disk, and the search runs on your machine. The passages that the agent reads go to the model of the agent, as anything else in the conversation does.

## Step 1: choose online or offline {#step-1}

| | Online | Windows, offline |
| --- | --- | --- |
| What starts the server | [`uvx`](https://docs.astral.sh/uv/), which downloads the package from PyPI and keeps it | The program that the [MSI](windows-offline-tutorial) installed |
| Before you connect | Run `uvx duckdb-vectors --help` once in a terminal | Nothing |
| First start | Downloads the embedding model and two DuckDB extensions, in the background | Uses the bundled ones |

Do not skip the first `uvx` run: some agents give a server 10 to 30 seconds to start, and the download of the package can take longer.

In the entries below, replace two paths: the folder to index, and the database file to create. Write them in full, because an agent starts the server from its own folder. Keep the database outside your repositories. If you already have a database, leave out `--index` and its folder.

## Step 2: add the entry {#step-2}

### Claude Code {#claude-code}

Save this as `.mcp.json` in your project folder. Claude Code asks you to approve the server when it starts.

::: code-group

```json [Online]
{
  "mcpServers": {
    "knowledge": {
      "command": "uvx",
      "args": [
        "duckdb-vectors",
        "mcp",
        "--index",
        "/Users/you/Documents/policies",
        "--database",
        "/Users/you/policies.duckdb"
      ]
    }
  }
}
```

```json [Windows, offline]
{
  "mcpServers": {
    "knowledge": {
      "command": "C:\\Users\\you\\AppData\\Local\\Programs\\duckdb-vectors\\duckdb-vectors.exe",
      "args": [
        "mcp",
        "--index",
        "C:\\Users\\you\\Documents\\policies",
        "--database",
        "C:\\Users\\you\\policies.duckdb"
      ]
    }
  }
}
```

:::

To have the server in all your projects instead, on macOS or Linux:

```shell
$ claude mcp add --scope user knowledge -- uvx duckdb-vectors mcp --index /Users/you/Documents/policies --database /Users/you/policies.duckdb
```

Check it with `claude mcp list`, or `/mcp` in a session. Vendor page: [MCP in Claude Code](https://code.claude.com/docs/en/mcp).

### Claude Desktop {#claude-desktop}

Open __Settings__, __Developer__, __Edit Config__. The file is `claude_desktop_config.json`, in `~/Library/Application Support/Claude/` on macOS and `%APPDATA%\Claude\` on Windows. Quit Claude Desktop completely and start it again after the change.

::: code-group

```json [Online]
{
  "mcpServers": {
    "knowledge": {
      "command": "uvx",
      "args": [
        "duckdb-vectors",
        "mcp",
        "--index",
        "/Users/you/Documents/policies",
        "--database",
        "/Users/you/policies.duckdb"
      ]
    }
  }
}
```

```json [Windows, offline]
{
  "mcpServers": {
    "knowledge": {
      "command": "C:\\Users\\you\\AppData\\Local\\Programs\\duckdb-vectors\\duckdb-vectors.exe",
      "args": [
        "mcp",
        "--index",
        "C:\\Users\\you\\Documents\\policies",
        "--database",
        "C:\\Users\\you\\policies.duckdb"
      ]
    }
  }
}
```

:::

On Windows, the [Claude Desktop extension](setup-windows-offline-procedure#claude-desktop-extension) does the same with no file to edit. Vendor page: [Connect to local MCP servers](https://modelcontextprotocol.io/docs/develop/connect-local-servers).

### Cursor {#cursor}

Edit `~/.cursor/mcp.json` for all your projects, or `.cursor/mcp.json` in one project. On Windows, `~` is `%USERPROFILE%`.

::: code-group

```json [Online]
{
  "mcpServers": {
    "knowledge": {
      "type": "stdio",
      "command": "uvx",
      "args": [
        "duckdb-vectors",
        "mcp",
        "--index",
        "/Users/you/Documents/policies",
        "--database",
        "/Users/you/policies.duckdb"
      ]
    }
  }
}
```

```json [Windows, offline]
{
  "mcpServers": {
    "knowledge": {
      "type": "stdio",
      "command": "C:\\Users\\you\\AppData\\Local\\Programs\\duckdb-vectors\\duckdb-vectors.exe",
      "args": [
        "mcp",
        "--index",
        "C:\\Users\\you\\Documents\\policies",
        "--database",
        "C:\\Users\\you\\policies.duckdb"
      ]
    }
  }
}
```

:::

On the date below, the documentation of Cursor redirects to that of Grok Build, which names the same files. Vendor page: [Model context protocol](https://cursor.com/docs/mcp).

### VS Code with GitHub Copilot {#vscode-copilot}

Edit `~/.copilot/mcp-config.json` for all your projects, or `.mcp.json` at the root of one workspace. On Windows, `~` is `%USERPROFILE%`. Then select __Copilot__ as the session target in the chat.

::: code-group

```json [Online]
{
  "mcpServers": {
    "knowledge": {
      "type": "stdio",
      "command": "uvx",
      "args": [
        "duckdb-vectors",
        "mcp",
        "--index",
        "/Users/you/Documents/policies",
        "--database",
        "/Users/you/policies.duckdb"
      ],
      "tools": [
        "*"
      ]
    }
  }
}
```

```json [Windows, offline]
{
  "mcpServers": {
    "knowledge": {
      "type": "stdio",
      "command": "C:\\Users\\you\\AppData\\Local\\Programs\\duckdb-vectors\\duckdb-vectors.exe",
      "args": [
        "mcp",
        "--index",
        "C:\\Users\\you\\Documents\\policies",
        "--database",
        "C:\\Users\\you\\policies.duckdb"
      ],
      "tools": [
        "*"
      ]
    }
  }
}
```

:::

Older instructions use `.vscode/mcp.json` with a `servers` key. That file belongs to the Local harness, which VS Code removes in February 2027. Vendor page: [MCP configuration reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration).

### Codex {#codex}

Edit `~/.codex/config.toml`, which the command line, the editor extension and the ChatGPT desktop app share. On Windows, `~` is `%USERPROFILE%`, and the single quotes let you write backslashes once.

::: code-group

```toml [Online]
[mcp_servers.knowledge]
command = "uvx"
args = [
  "duckdb-vectors",
  "mcp",
  "--index",
  "/Users/you/Documents/policies",
  "--database",
  "/Users/you/policies.duckdb",
]
startup_timeout_sec = 30
```

```toml [Windows, offline]
[mcp_servers.knowledge]
command = 'C:\Users\you\AppData\Local\Programs\duckdb-vectors\duckdb-vectors.exe'
args = [
  'mcp',
  '--index',
  'C:\Users\you\Documents\policies',
  '--database',
  'C:\Users\you\policies.duckdb',
]
startup_timeout_sec = 30
```

:::

Check it with `codex mcp list`, or `/mcp` in a session. Vendor page: [Model Context Protocol](https://developers.openai.com/codex/mcp).

### Kilo Code {#kilo-code}

Edit `~/.config/kilo/kilo.jsonc` for all your projects, or `.kilo/kilo.jsonc` in one project. The key is `mcp`, and `command` holds the program and its arguments in one list.

::: code-group

```json [Online]
{
  "mcp": {
    "knowledge": {
      "type": "local",
      "command": [
        "uvx",
        "duckdb-vectors",
        "mcp",
        "--index",
        "/Users/you/Documents/policies",
        "--database",
        "/Users/you/policies.duckdb"
      ],
      "enabled": true
    }
  }
}
```

```json [Windows, offline]
{
  "mcp": {
    "knowledge": {
      "type": "local",
      "command": [
        "C:\\Users\\you\\AppData\\Local\\Programs\\duckdb-vectors\\duckdb-vectors.exe",
        "mcp",
        "--index",
        "C:\\Users\\you\\Documents\\policies",
        "--database",
        "C:\\Users\\you\\policies.duckdb"
      ],
      "enabled": true
    }
  }
}
```

:::

See its state in __Settings__, __Agent Behaviour__, __MCP Servers__. Vendor page: [Using MCP in Kilo Code](https://kilo.ai/docs/automate/mcp/using-in-kilo-code).

### Kiro {#kiro}

Edit `~/.kiro/settings/mcp.json`, which Kiro IDE and Kiro CLI share, or `.kiro/settings/mcp.json` in one workspace. On Windows, `~` is `%USERPROFILE%`. Saving the file reconnects the server.

::: code-group

```json [Online]
{
  "mcpServers": {
    "knowledge": {
      "command": "uvx",
      "args": [
        "duckdb-vectors",
        "mcp",
        "--index",
        "/Users/you/Documents/policies",
        "--database",
        "/Users/you/policies.duckdb"
      ],
      "autoApprove": [
        "describe_database",
        "search",
        "list_documents",
        "read_document"
      ]
    }
  }
}
```

```json [Windows, offline]
{
  "mcpServers": {
    "knowledge": {
      "command": "C:\\Users\\you\\AppData\\Local\\Programs\\duckdb-vectors\\duckdb-vectors.exe",
      "args": [
        "mcp",
        "--index",
        "C:\\Users\\you\\Documents\\policies",
        "--database",
        "C:\\Users\\you\\policies.duckdb"
      ],
      "autoApprove": [
        "describe_database",
        "search",
        "list_documents",
        "read_document"
      ]
    }
  }
}
```

:::

`autoApprove` lets the agent call these tools without asking, because they only read. Add the others that you want; `index` and `cluster_documents` write the index. Leave out `update_vocabulary` and `assign_labels`, which write files.

A custom agent of Kiro CLI also needs `"includeMcpJson": true`. Vendor page: [MCP configuration](https://kiro.dev/docs/mcp/configuration/).

### OpenCode {#opencode}

Edit `~/.config/opencode/opencode.json` for all your projects, or `opencode.json` in one project. The servers are under `mcp.servers`.

::: code-group

```json [Online]
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "knowledge": {
        "type": "local",
        "command": [
          "uvx",
          "duckdb-vectors",
          "mcp",
          "--index",
          "/Users/you/Documents/policies",
          "--database",
          "/Users/you/policies.duckdb"
        ],
        "cwd": "/Users/you",
        "pool": true
      }
    }
  }
}
```

```json [Windows, offline]
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "knowledge": {
        "type": "local",
        "command": [
          "C:\\Users\\you\\AppData\\Local\\Programs\\duckdb-vectors\\duckdb-vectors.exe",
          "mcp",
          "--index",
          "C:\\Users\\you\\Documents\\policies",
          "--database",
          "C:\\Users\\you\\policies.duckdb"
        ],
        "cwd": "C:\\Users\\you",
        "pool": true
      }
    }
  }
}
```

:::

`cwd` and `pool` make all your projects share one server. Without them, OpenCode starts one server per open project. Check it with `opencode mcp list`. Vendor page: [MCP servers](https://opencode.ai/docs/mcp-servers/).

## Step 3: ask a question {#step-3}

Ask something that your documents answer, and name the server the first time:

```text
How long do we keep old invoices? Search the knowledge server and cite the source.
```

The agent calls `search` and names the file of each passage. While the first indexing runs, results may be incomplete: ask the agent to call `describe_database` to see the progress. The [MCP reference](mcp-reference) describes every tool.

## How do I make the agent search without being told? {#skill}

Install the skill [`duckdb-vectors`](agents-reference#installation) first: it tells the agent when to use a knowledge base, and which tool answers which question.

Then, if the agent still misses your subjects, add a skill of your own that names them. Save it as `search-knowledge/SKILL.md` in the skills folder of your agent: `~/.claude/skills/` for Claude Code, `~/.kiro/skills/` for Kiro, `~/.config/opencode/skills/` for OpenCode.

```markdown
---
name: search-knowledge
description: >
  Ground an answer in our own documents through the knowledge MCP server.
  Use this whenever a question is about how we do things: conventions,
  policies, past decisions, procedures, or "what do our docs say about X".
  Do NOT use for general programming knowledge or for code in this repository.
---

# Search our documents

1. Call the `search` tool of the `knowledge` server with the question in plain
   words, plus any literal identifier such as an acronym or a product name.
2. Answer from the text of the top hits and cite the `locator` of each one.
3. If the hits do not answer the question, say so instead of filling the gap.
```

Write the description for your own documents: name what they hold, and the phrases that your team uses. An agent reads only the name and the description until it needs the skill.

## How do I refresh the index? {#refresh}

With `--index`, the server also has an `index` tool: ask the agent to index the folder again after you change documents. Restarting the server does the same. Only the files that changed are embedded again, and your documents are never modified.

## Can several agents share one index? {#share}

Yes. Point their entries at the same database file. Each agent starts its own server, which opens the file only for the time of a call. If another one holds it, the server waits up to `DUCKDB_VECTORS_LOCK_TIMEOUT` seconds, 10 by default.

## What if the server does not start? {#troubleshooting}

- __The program is not found.__ An application started from the desktop may not see the `PATH` of your terminal. Replace `uvx` by its full path, which `which uvx` prints, or `Get-Command uvx` in PowerShell.
- __The agent gives up at the first start.__ Run `uvx duckdb-vectors --help` once, then reconnect the server.
- __The file is not valid JSON.__ Double each backslash of a Windows path.
- __The database is locked by another process.__ A first indexing of a large folder is probably running. Wait for it to end.

To check the index without the agent:

```shell
$ uvx duckdb-vectors status --database /Users/you/policies.duckdb
```

## When were these entries checked? {#checked}

On 2026-12-21, against the vendor page of each agent. Some were also run on macOS, with a current build of `duckdb-vectors`:

| Agent | What was run |
| --- | --- |
| Claude Code 2.1.207 | The server connects, and the agent answers with its source |
| Kilo Code 7.10.0 | The server connects |
| Codex 0.158.0 | The command line reads the entry |
| OpenCode 2.4.3 | `opencode mcp add` writes an entry of this shape |
| Claude Desktop, Cursor, VS Code with Copilot, Kiro | Nothing, vendor page only |

The Windows entries were not run in an agent on Windows. If one is wrong, please open an [issue](https://github.com/bernard357/duckdb-vectors/issues).

## Next steps {#next-steps}

- [Give a memory to an agent](setup-agent-memory-procedure): let it keep notes from one session to the next.
- [Build a knowledge base](build-knowledge-base-procedure): prepare documents that retrieve well.
- [Inspect a knowledge base](inspect-knowledge-base-procedure): check what the index holds.
- [Connect to your agent or editor](connect-guide): frameworks, and the choice between SDK and MCP.
