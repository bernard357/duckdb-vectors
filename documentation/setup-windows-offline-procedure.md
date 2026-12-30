---
sidebar_label: Set up Windows machines
description: "Deploy the offline Windows package, choose or add an embedding model, and solve the known problems."
---

# Set up Windows machines, offline

The Windows package installs `duckdb-vectors` for one user account, with no admin rights and no network. This page is for what comes after, or around, the [five-minute tutorial](windows-offline-tutorial): deploying it, choosing a model, and solving a problem.

## What does the MSI install? {#what-is-installed}

One folder, `%LOCALAPPDATA%\Programs\duckdb-vectors\`, which it adds to your user `PATH`. It holds a Python runtime, the package and its dependencies, the Visual C++ runtime, the DuckDB extensions, the OCR models, and two embedding models with their licences.

The installed command runs in offline mode by default, so it never tries the network. Check it with `config`, which prints each setting with its origin:

```powershell
duckdb-vectors config
```

`models_folder` and `offline` show the origin `default`. A flag, a `DUCKDB_VECTORS_*` variable or a manifest key still wins over these defaults.

## How do I install it on many machines? {#silent-install}

Run the MSI without any dialog, from a script or a management tool:

```powershell
msiexec /i duckdb-vectors-YY.MM.DD.msi /qn
```

The version is the date of the release: `v261209` gives `duckdb-vectors-26.12.9.msi`.

## What if the install is blocked? {#blocked}

| What you see | Why | What to do |
| --- | --- | --- |
| __Windows protected your PC__ | The MSI is [not signed yet](code-signing-policy). | Choose __More info__, then __Run anyway__. If there is no such button, ask your IT team to allow the file. |
| Error 1625, __This installation is forbidden by system policy__ | A policy keeps users from installing software, as Windows Server does by default. | Ask your IT team to deploy the MSI, with Intune or Group Policy. |

## Install it as a Claude Desktop extension {#claude-desktop-extension}

If you only use `duckdb-vectors` from Claude Desktop, skip the MSI and the JSON above: install the extension instead. It carries the same program, models and offline mode, and Claude Desktop starts and stops the server for you.

1. On a connected machine, download `duckdb-vectors-windows.mcpb` from the same [release](https://github.com/bernard357/duckdb-vectors/releases), about 0.9 GB, and copy it to the offline machine.
2. Double-click the file, or drag it onto __Settings__, __Extensions__ in Claude Desktop. The extension is not signed, so Claude Desktop may ask you to confirm that you trust it.
3. Choose your __Documents folder__ in the dialog. Sub-folders are searched too.
4. Ask Claude a question about your documents.

The server indexes the folder in the background when Claude Desktop starts it, and answers at once with what it has indexed so far. Ask Claude for the indexing progress, or to re-index the folder after you add documents: the `describe_database` and `index` tools of the [MCP reference](mcp-reference) do that.

The database is `%USERPROFILE%\AppData\Local\duckdb-vectors\claude-desktop.duckdb`. When you choose another folder in the settings of the extension, the chunks of the old folder stay in it and may come up in results: to start again, turn the extension off, delete the file, and turn it on.

Prefer the MSI when you need the CLI, another MCP client, several folders, or EmbeddingGemma 2: the extension searches one folder with the default model. You can install both.

## Which model should I use? {#which-model}

| Model | Reads | Speed on a laptop CPU | Use it for |
| --- | --- | --- | --- |
| `local:minishlab/potion-multilingual-128M` (default) | 512 tokens | fast | most folders, in any language |
| `huggingface:onnx-community/embeddinggemma-2-ONNX` | 2,048 tokens | about 450 times slower | long chunks, when quality matters more than time |

Both give vectors of 256 values, so their databases have the same size. To use EmbeddingGemma 2, name it when you index:

```powershell
duckdb-vectors index C:\Users\you\Documents\policies --database C:\Users\you\long.duckdb --embeddings huggingface:onnx-community/embeddinggemma-2-ONNX
```

The database records the model that built it. `search` and `mcp` refuse another one and name both, so pass the same `--embeddings` to them, set `DUCKDB_VECTORS_EMBEDDINGS`, or put `embeddings.model` in a [manifest](settings-reference).

## Where are the models? {#models}

In `%LOCALAPPDATA%\Programs\duckdb-vectors\app\duckdb_vectors_app\models\`, in the cache layout of Hugging Face. The licence or model card of each model sits next to its weights.

## How do I add another model? {#another-model}

On a connected machine with `duckdb-vectors` installed, fetch the models into a folder, the bundled ones included if you still want them:

```powershell
duckdb-vectors fetch-models local:minishlab/potion-multilingual-128M local:google/embeddinggemma-300m --to D:\models
```

Files already in the folder are not downloaded again. Copy the folder to the offline machine and point the installed command at it, for your user account:

```powershell
setx DUCKDB_VECTORS_MODELS_FOLDER D:\models
```

The folder replaces the bundled one, it does not add to it. The [embedders reference](embedders-reference#offline-use) lists the models and the backends that `fetch-models` accepts.

## What happens when a model is missing? {#missing-model}

The command stops at once, with exit status 1 and a message that names the model, the folder, and any file that an interrupted fetch left out. Offline mode never waits on a network that it cannot reach. Fetch the model on a connected machine as above.

## How do I allow downloads? {#allow-downloads}

On a machine with a network connection, turn offline mode off to let the command download a model that is not in the folder:

```powershell
setx DUCKDB_VECTORS_OFFLINE false
```

Downloads then go to the model folder. The [settings reference](settings-reference) has both settings.

## Which releases have a known problem? {#known-problems}

Install the latest release to avoid all of them.

| Release | Problem |
| --- | --- |
| v261209 | A silent install by a user without admin rights fails with error 1603, because the MSI locks its own folder to administrators. |
| v261209 and v261211 | `index` fails without internet access, with __Failed to download extension "fts"__: the MSI does not carry the DuckDB extensions. |
| up to v261211.210249 | The program is installed under `%LOCALAPPDATA%\Programs\Bernard Paques\duckdb-vectors\`. After an upgrade, correct that path in the configuration of your MCP clients. |
| v261212 | The command crashes when security software injects an old `msvcp140.dll`, as the next section explains. |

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

- [Connect a coding agent](coding-agents-guide): the entry of each client for the installed program.
- [Build a knowledge base](build-knowledge-base-procedure): prepare documents that retrieve well.
- [CLI reference](cli-reference): every command and option.
