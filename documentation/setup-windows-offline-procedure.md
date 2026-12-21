---
sidebar_label: Windows offline install
description: "Install duckdb-vectors on Windows from one MSI, without admin rights, and index and search with no network connection."
---

# Install duckdb-vectors on Windows, offline

Install `duckdb-vectors` on a Windows machine that has no network connection, or that may not download anything. One MSI file carries everything: a Python runtime, the package and its dependencies, the Visual C++ runtime, the OCR models, and two embedding models with their licences. It installs for your user account only and needs no admin rights.

```mermaid
flowchart LR
    Release[GitHub release] -->|download once| MSI[duckdb-vectors-YY.MM.DD.msi]
    MSI -->|copy to the machine, install per user| Exe[duckdb-vectors.exe on your PATH]
    Exe --> Models[bundled models, offline mode on]
    Exe --> DB[(your .duckdb file)]
    Docs[your folder of documents] -->|index| DB
    Client[MCP client] -->|search| Exe
```

## What do you need? {#what-do-you-need}

- Windows 10 or 11, 64-bit, with about 2 GB of free disk space.
- A machine with a network connection, once, to download the MSI (about 0.9 GB), and a way to copy it to the offline machine.
- A folder of documents to search: Markdown, text or PDF files, scanned PDF files included.

## Step 1: download the installer {#step-1}

On a connected machine, open the [releases of duckdb-vectors](https://github.com/bernard357/duckdb-vectors/releases) and download `duckdb-vectors-YY.MM.DD.msi` from the latest release. The version is the date of the release: `v261209` gives `duckdb-vectors-26.12.9.msi`.

Copy the file to the offline machine.

## Step 2: install it {#step-2}

Double-click the MSI. It installs under `%LOCALAPPDATA%\Programs\duckdb-vectors\` and adds that folder to your user `PATH`. No elevation prompt appears.

Releases up to v261211.210249 install under `%LOCALAPPDATA%\Programs\Bernard Paques\duckdb-vectors\`. After an upgrade from one of them, correct that path wherever you wrote it, such as in the configuration of an MCP client.

The MSI is not signed, so Windows SmartScreen may say __Windows protected your PC__. Choose __More info__, then __Run anyway__. Your organization may block unsigned installers: ask your IT team to allow this one.

If the install stops with error 1625, __This installation is forbidden by system policy__, a policy of your organization keeps users from installing software, as Windows Server does by default. Ask your IT team to deploy the MSI for you, with Intune or Group Policy.

To install without any dialog, for example from a script:

```shell
$ msiexec /i duckdb-vectors-26.12.9.msi /qn
```

The MSI of v261209 cannot be installed this way by a user without admin rights: it fails with error 1603, because it locks its own folder to administrators. Use a later release.

Open a new terminal, so that it reads the new `PATH`, and check the command:

```shell
$ duckdb-vectors --help
```

## Step 3: index and search a folder {#step-3}

Index a folder of documents into a database file, then search it:

```shell
$ duckdb-vectors index C:\Users\you\Documents\policies --recursive --database C:\Users\you\policies.duckdb
$ duckdb-vectors search "travel expenses abroad" --database C:\Users\you\policies.duckdb
```

In a terminal, each hit is printed with its title, its file, its score and a snippet of its text. Add `--output json` to get every field, for a script. A scanned page is read with the bundled OCR, on your machine.

On a machine without internet access, `index` fails with the MSI of v261209 and v261211, with __Failed to download extension "fts"__: these releases do not carry the DuckDB extensions that indexing needs. Use a later release, which ships them.

The installed command uses its bundled models and DuckDB extensions, and runs in offline mode by default, so it never tries the network. Check it with `config`, which prints each setting with its origin:

```shell
$ duckdb-vectors config
```

`models_folder` and `offline` show the origin `default`. A flag, a `DUCKDB_VECTORS_*` variable or a manifest key still wins over these defaults.

## Step 4: connect an MCP client {#step-4}

An agent reaches the same database through the MCP server. Add an entry like this one to the `mcpServers` of your client's configuration, for example `%APPDATA%\Claude\claude_desktop_config.json` for Claude Desktop:

```json
{
  "mcpServers": {
    "policies": {
      "command": "C:\\Users\\you\\AppData\\Local\\Programs\\duckdb-vectors\\duckdb-vectors.exe",
      "args": [
        "mcp",
        "--index",
        "C:\\Users\\you\\Documents\\policies",
        "--recursive",
        "--database",
        "C:\\Users\\you\\policies.duckdb"
      ]
    }
  }
}
```

- __Give the full path of the program.__ A client that was already running when you installed does not see the new `PATH` until it restarts, and some clients start servers without a shell.
- __Double the backslashes__ in JSON.
- __`--index`__ makes the server index the folder in the background at start-up, so it answers `search` at once. The [MCP reference](mcp-reference) lists the tools.

Restart the client and ask it a question about your documents.

## Install it as a Claude Desktop extension {#claude-desktop-extension}

If you only use `duckdb-vectors` from Claude Desktop, skip the MSI and the JSON above: install the extension instead. It carries the same program, models and offline mode, and Claude Desktop starts and stops the server for you.

1. On a connected machine, download `duckdb-vectors-windows.mcpb` from the same [release](https://github.com/bernard357/duckdb-vectors/releases), about 0.9 GB, and copy it to the offline machine.
2. Double-click the file, or drag it onto __Settings__, __Extensions__ in Claude Desktop. The extension is not signed, so Claude Desktop may ask you to confirm that you trust it.
3. Choose your __Documents folder__ in the dialog. Sub-folders are searched too.
4. Ask Claude a question about your documents.

The server indexes the folder in the background when Claude Desktop starts it, and answers at once with what it has indexed so far. Ask Claude for the indexing progress, or to re-index the folder after you add documents: the `report` and `index` tools of the [MCP reference](mcp-reference) do that.

The database is `%USERPROFILE%\AppData\Local\duckdb-vectors\claude-desktop.duckdb`. When you choose another folder in the settings of the extension, the chunks of the old folder stay in it and may come up in results: to start again, turn the extension off, delete the file, and turn it on.

Prefer the MSI when you need the CLI, another MCP client, several folders, or EmbeddingGemma 2: the extension searches one folder with the default model. You can install both.

## Which model should I use? {#which-model}

| Model | Reads | Speed on a laptop CPU | Use it for |
| --- | --- | --- | --- |
| `local:minishlab/potion-multilingual-128M` (default) | 512 tokens | fast | most folders, in any language |
| `huggingface:onnx-community/embeddinggemma-2-ONNX` | 2,048 tokens | about 450 times slower | long chunks, when quality matters more than time |

Both give vectors of 256 values, so their databases have the same size. To use EmbeddingGemma 2, name it when you index:

```shell
$ duckdb-vectors index C:\Users\you\Documents\policies --recursive --database C:\Users\you\long.duckdb --embeddings huggingface:onnx-community/embeddinggemma-2-ONNX
```

A database does not record its model yet. __Pass the same `--embeddings` to `search` and `mcp`__, or set `DUCKDB_VECTORS_EMBEDDINGS`, or put `embeddings.model` in a [manifest](manifest-reference). Searched with the other model, the database returns results that look valid but rank the wrong chunks.

## Where are the models? {#models}

In `%LOCALAPPDATA%\Programs\duckdb-vectors\app\duckdb_vectors_app\models\`, in the cache layout of Hugging Face. The licence or model card of each model sits next to its weights.

## How do I add another model? {#another-model}

On a connected machine with `duckdb-vectors` installed, fetch the models into a folder, the bundled ones included if you still want them:

```shell
$ duckdb-vectors fetch-models local:minishlab/potion-multilingual-128M local:google/embeddinggemma-300m --to D:\models
```

Files already in the folder are not downloaded again. Copy the folder to the offline machine and point the installed command at it, for your user account:

```shell
$ setx DUCKDB_VECTORS_MODELS_FOLDER D:\models
```

The folder replaces the bundled one, it does not add to it. The [embedders reference](embedders-reference#offline-use) lists the models and the backends that `fetch-models` accepts.

## What happens when a model is missing? {#missing-model}

The command stops at once, with exit status 1 and a message that names the model, the folder, and any file that an interrupted fetch left out. Offline mode never waits on a network that it cannot reach. Fetch the model on a connected machine as above.

## How do I allow downloads? {#allow-downloads}

On a machine with a network connection, turn offline mode off to let the command download a model that is not in the folder:

```shell
$ setx DUCKDB_VECTORS_OFFLINE false
```

Downloads then go to the model folder. The [configuration reference](configuration-reference) has both settings.

## Why does it warn about msvcp140.dll? {#foreign-runtime}

Some security software, such as McAfee Endpoint Security, loads its own `msvcp140.dll` into every program that starts. Windows then gives that copy to every part of the program that asks for this name, and an old copy makes modules built for a newer runtime crash with an `AccessViolationException`. The command prints a warning when this happens:

```text
warning: msvcp140.dll is loaded from C:\Program Files\McAfee\Endpoint Security\Threat Prevention, not from the program folder; a module built for a newer runtime may crash.
```

Version 26.12.12 crashes this way. Later versions give their own renamed copy to each module that needs the C++ runtime, and indexing Markdown or text files no longer loads the OCR engine. If the command still crashes, it prints the Python stack before it stops: report it in an [issue](https://github.com/bernard357/duckdb-vectors/issues), with the warning line. In the meantime, ask your IT team whether the security software can stop injecting into `duckdb-vectors.exe`.

## How do I uninstall it? {#uninstall}

Open __Settings__, __Apps__, select __duckdb-vectors__, then __Uninstall__. This removes the program, the bundled models and the `PATH` entry. Your databases and your documents stay where you put them.

To remove the Claude Desktop extension, open __Settings__, __Extensions__ in Claude Desktop, select __duckdb-vectors__, then __Uninstall__. Delete its database file yourself if you no longer need it.

## Next steps {#next-steps}

- [Build a knowledge base](build-knowledge-base-procedure): prepare documents that retrieve well.
- [Connect to your agent or editor](connect-guide): the other clients and their settings.
- [CLI reference](cli-reference): every command and option.
