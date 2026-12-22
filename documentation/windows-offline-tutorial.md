---
description: "From the MSI on your disk to a cited answer in a coding agent on Windows, in five minutes and with no download."
level: beginner
time: 5 minutes, with the MSI on disk
path: MCP
---

# Try it on Windows, offline

In five minutes you will install `duckdb-vectors` from one file, index two small pages, and get an answer with its source in your coding agent. Nothing is downloaded on the way, and no admin rights are needed.

The five minutes start with the MSI on your disk. It weighs about 0.9 GB, because it carries the program, the models and the OCR engine.

You need:

- Windows 10 or 11, 64-bit, with about 2 GB of free disk space.
- The file `duckdb-vectors-YY.MM.DD.msi`. Get it from the [releases](https://github.com/bernard357/duckdb-vectors/releases) on a connected machine, and copy it over.
- A coding agent that already works on this machine. This page uses Claude Code, and [Connect a coding agent](coding-agents-guide) covers the others.

Searching needs no network. Your agent still has to reach its own model, and the passages that it reads go to that model.

## Step 1: install the MSI {#step-1}

Double-click the MSI. No elevation prompt appears.

The file is not signed, so Windows may say __Windows protected your PC__. Choose __More info__, then __Run anyway__. If your organization blocks the install, see [what to ask your IT team](setup-windows-offline-procedure#blocked).

Open a __new__ PowerShell window, so that it finds the command, and check it:

```powershell
duckdb-vectors --help
```

## Step 2: write two pages {#step-2}

Paste this in PowerShell. It creates a folder with a policy and a how-to:

```powershell
mkdir $HOME\kb-demo\kb
cd $HOME\kb-demo
Set-Content kb\retention-policy.md -Value '# Retention policy', '', 'We keep invoices and contracts for seven years. After that, the finance team deletes them.'
Set-Content kb\rotate-keys.md -Value '# Rotate an access key', '', 'Create a new key, update the service that uses it, then disable the old key.'
```

## Step 3: index and search {#step-3}

```powershell
duckdb-vectors index kb
duckdb-vectors search "how long do we keep old bills?" --top-k 1
```

The first command writes everything into one file, `vectors.duckdb`. The second one shows the retention policy, although the question says "bills" and the page says "invoices".

## Step 4: connect your coding agent {#step-4}

Create the file `.mcp.json` in the same folder:

```powershell
New-Item .mcp.json
notepad .mcp.json
```

Paste this, save and close. There is nothing to adapt, because Claude Code replaces `${LOCALAPPDATA}` itself:

```json
{
  "mcpServers": {
    "knowledge": {
      "command": "${LOCALAPPDATA}\\Programs\\duckdb-vectors\\duckdb-vectors.exe",
      "args": ["mcp", "--database", "vectors.duckdb"]
    }
  }
}
```

## Step 5: ask a question {#step-5}

Start the agent from this folder, and approve the `knowledge` server when it asks:

```powershell
claude
```

Then ask:

```text
How long do we keep old invoices? Search the knowledge server and cite the source.
```

The answer says seven years and names `retention-policy.md`. You now have a coding agent that searches your files on your machine.

If the agent does not find the server, type `/mcp` to see its state. The program must be at the path given in `.mcp.json`: `Get-Command duckdb-vectors` prints where it is.

## Use your own documents {#your-documents}

Replace the `args` in `.mcp.json` with your folder and a database file of its own:

```json
"args": [
  "mcp",
  "--index", "C:\\Users\\you\\Documents\\policies",
  "--database", "C:\\Users\\you\\policies.duckdb"
]
```

Double each backslash. With `--index`, the server indexes the folder and its sub-folders in the background each time it starts, and answers with what it has so far. Markdown, text, PDF, HTML and office files are read, scanned PDF pages included.

## Next steps

- [Connect a coding agent](coding-agents-guide): Cursor, Copilot, Codex and the others, offline too.
- [Set up Windows machines](setup-windows-offline-procedure): choose a model, deploy to many machines, solve a problem.
- [Build a knowledge base](build-knowledge-base-procedure): prepare documents that retrieve well.
