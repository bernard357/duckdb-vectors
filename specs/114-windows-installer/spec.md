# Feature Specification: An all-inclusive Windows installer that runs offline

**Feature Branch**: `114-windows-installer`

**Created**: 2026-12-09

**Status**: Draft

**Sources**: #114 and its spike report (Briefcase, 2026-12-09); depends on #111 (Windows CI); relies on background indexing from #112; `src/duckdb_vectors/embedders/huggingface.py`; `src/windows_installer/`

**Input**: User description: "Ship an all-inclusive Windows installer (per-user MSI built with Briefcase) that runs duckdb-vectors as a CLI and as an MCP server with no network connection. It bundles Python, the dependencies, the Visual C++ runtime DLLs, two permissive embedding models (potion-multilingual-128M default; EmbeddingGemma 2 q8 text model cut to 256 dimensions, 2,048-token window, as options on the existing hf: backend: chosen ONNX file only, empty multimodal feeds, trained prompts, batches of 8), the RapidOCR models and each model's licence. Adds `duckdb-vectors fetch-models --to DIR`, one model-folder key read by fastembed and huggingface_hub, and an offline mode that fails at once naming the model and folder. A release workflow builds the MSI on windows-latest and attaches it to the GitHub release."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Install once, search offline (Priority: P1)

A user on a locked-down corporate Windows laptop has no access to public package indexes and no admin rights. They download one MSI from the GitHub release, install it for themselves, open a new terminal and run `duckdb-vectors index` on a folder of PDF files, some of them scanned, then `duckdb-vectors search`. They also point their MCP client at `duckdb-vectors mcp --index FOLDER`. Nothing reaches the network, and nothing else needs installing.

**Why this priority**: It is the friction #114 reports: the install is the first and biggest barrier on the machines where local RAG fits best.

**Independent Test**: On a clean Windows VM with the network disabled, without the Visual C++ runtime, as a standard user: install the MSI, index `fixtures/pdf/`, search for the marker words of the scanned fixture, and call the `search` tool through `mcp --index`.

**Acceptance Scenarios**:

1. **Given** a standard user with no admin rights, **When** they run the MSI, **Then** it installs for that user only, with no elevation prompt [FR-085].
2. **Given** the MSI installed and a new terminal, **When** the user types `duckdb-vectors --help`, **Then** the command runs and names itself `duckdb-vectors` [FR-086].
3. **Given** the network disabled, **When** the user indexes a folder of PDF files including a scanned one, with the default model, **Then** indexing completes and the scanned page is searchable [FR-087, FR-088, FR-090].
4. **Given** the network disabled, **When** an MCP client starts `duckdb-vectors mcp --index FOLDER`, **Then** the server answers `search` while it indexes [FR-087].
5. **Given** a machine without the Visual C++ runtime, **When** the installed command loads the ONNX stack, **Then** it runs without a runtime conflict [FR-089].
6. **Given** the installed product, **When** the user looks next to each bundled model, **Then** they find its licence file [FR-091].

---

### User Story 2 - A missing model fails at once, with a clear message (Priority: P1)

The installed product works offline by default. When a manifest names a model that is not in the model folder, the command fails at once and says which model is missing and which folder was searched, instead of timing out on a network it cannot reach. A Python user on a connected machine can turn the same offline mode on, and point the package at a model folder of their own.

**Why this priority**: Without it, the first wrong model name on an offline laptop looks like a hang, and the bundled models cannot be found by both embedding backends.

**Independent Test**: With the network blocked in tests, set a model folder and the offline mode, ask for a model that is missing, and check the error text and that it comes at once.

**Acceptance Scenarios**:

1. **Given** a model folder holding a model, **When** a manifest names that model, **Then** both the `local:` and the `hf:` backends load it from that folder [FR-092].
2. **Given** the offline mode on and a model absent from the folder, **When** a command needs the model, **Then** it fails within a few seconds with a message that names the model and the folder [FR-093].
3. **Given** the installed product, **When** the user sets nothing, **Then** the model folder is the bundled one and the offline mode is on; a setting of the user overrides either [FR-094].

---

### User Story 3 - Fetch a model on a connected machine (Priority: P2)

A user who wants a model that the installer does not bundle fetches it on a connected machine with `duckdb-vectors fetch-models MODEL --to DIR`, copies the folder to the offline laptop, and points the model folder at it. The build of the installer uses the same command to fetch the bundled models.

**Why this priority**: It turns the offline install from a fixed pair of models into an open one, and gives the build one way to gather the models.

**Independent Test**: With a stubbed downloader, fetch a model into a temporary folder, then load it from that folder with the offline mode on and the network blocked.

**Acceptance Scenarios**:

1. **Given** a connected machine, **When** the user runs `fetch-models MODEL --to DIR`, **Then** the folder holds what the backend needs to load the model offline, and the command prints what it wrote and its size [FR-095].
2. **Given** an `hf:` model with an ONNX file option, **When** it is fetched, **Then** only that ONNX file, its external data and the tokenizer files are downloaded [FR-096].
3. **Given** a model already in the folder, **When** it is fetched again, **Then** nothing is downloaded again [FR-095].

---

### User Story 4 - A long-window model for long chunks (Priority: P2)

Chunks of about 300 words often go past the 512-token window of the default model, so their end is never embedded. The user picks the bundled EmbeddingGemma 2 model in the manifest and gets a 2,048-token window and vectors as small as the default's, at the cost of slower indexing, which runs in the background.

**Why this priority**: On the HSVH book, 27% of the chunks go past 512 tokens; the benchmark in #114 shows EmbeddingGemma 2 fixes the vector misses of the default model.

**Independent Test**: With a stubbed ONNX session and tokenizer, embed a query and a passage and check the feeds, prompts, window, batch size and output size.

**Acceptance Scenarios**:

1. **Given** the EmbeddingGemma 2 options, **When** a passage and a query are embedded, **Then** each gets the prompt the model was trained with [FR-097].
2. **Given** a text longer than 2,048 tokens, **When** it is embedded, **Then** the first 2,048 tokens are used [FR-098].
3. **Given** the output size set to 256, **When** a vector is produced, **Then** it has 256 values and unit length [FR-098].
4. **Given** a graph that also expects image, video and audio inputs, **When** text is embedded, **Then** those inputs are fed empty and the pooled sentence output is read [FR-099].
5. **Given** 256 chunks to index, **When** they are embedded, **Then** they go in batches of at most 8 [FR-100].
6. **Given** the full HSVH reference set, **When** EmbeddingGemma 2 is scored against the default model, **Then** the results are posted on #114 before the model ships [FR-101].

---

### User Story 5 - Every release carries the installer (Priority: P3)

The maintainer tags a release. A workflow builds the MSI on a Windows runner, with both models and their licences, checks that it installs and searches, and attaches it to the GitHub release next to the wheel on PyPI.

**Why this priority**: Without it, the installer is a one-off; with it, users always find one MSI per version.

**Independent Test**: Run the workflow by hand on a tag of a fork or a test tag, and check that the release carries the MSI and that the workflow ran the install check.

**Acceptance Scenarios**:

1. **Given** a `vYYMMDD` tag, **When** the release workflow runs, **Then** the MSI is attached to the GitHub release of that tag, and is not kept as a workflow artifact [FR-102].
2. **Given** the built MSI, **When** the workflow installs it and runs the self-check, index and search, **Then** a failure of any step fails the release [FR-103].
3. **Given** the MSI, **When** its version is read, **Then** it matches the version of the wheel of the same tag [FR-104].

### Edge Cases

- The model folder holds a partial download (interrupted fetch): the offline mode reports the model as missing, naming the file that is absent, rather than crashing in the ONNX runtime.
- The user installs a newer MSI over an older one: the upgrade replaces the program and its models, and keeps the user's databases and manifests.
- A manifest asks for a model by an alias of a bundled one (`fastembed:` instead of `local:`): it resolves to the bundled files.
- The user's own environment sets `HF_HUB_OFFLINE=0` or a Hugging Face cache path: the setting of the product wins only when the user set nothing for duckdb-vectors itself.
- The install path contains spaces or non-ASCII characters (a user name with accents): every command still runs.
- A second user on the same machine installs the MSI: each user has their own copy, and neither needs the other's.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-085**: The Windows installer MUST be one MSI that installs for the current user, under their profile, without admin rights or an elevation prompt, and uninstalls cleanly.
- **FR-086**: After install, `duckdb-vectors` MUST run from a new terminal under that name, with every command of the package, and its help MUST name it `duckdb-vectors`.
- **FR-087**: The installed product MUST index, search and serve MCP with no network connection, using only what the MSI installed.
- **FR-088**: The MSI MUST bundle a Python runtime and every runtime dependency of the package, so that nothing depends on what the machine has.
- **FR-089**: The MSI MUST place the Visual C++ runtime libraries that the ONNX stack needs next to the program.
- **FR-090**: The MSI MUST bundle `minishlab/potion-multilingual-128M` as the default model, the EmbeddingGemma 2 text model at q8, and the RapidOCR models.
- **FR-091**: Each bundled model MUST have its licence file next to its weights. Only models under a licence that needs no acceptance dialog may be bundled.
- **FR-092**: One setting, as a manifest key and as an environment variable, MUST name a model folder that both the `local:` and the `hf:` backends read models from.
- **FR-093**: An offline mode, as a manifest key and as an environment variable, MUST stop every model download; a model absent from the model folder MUST then fail at once with a message that names the model and the folder searched.
- **FR-094**: The installed command MUST default to the bundled model folder and to the offline mode, unless the user sets either.
- **FR-095**: `duckdb-vectors fetch-models MODEL --to DIR` MUST download a model into a folder in the layout that FR-092 reads, skip files already there, and print what it wrote and the size.
- **FR-096**: The `hf:` backend MUST take the ONNX file to load as an option, and MUST then download only that file, its external data and the tokenizer files, never the whole ONNX folder of the repository.
- **FR-097**: The `hf:` backend MUST accept a query prompt and a passage prompt; for EmbeddingGemma 2 they are `task: search result | query: ` and `title: none | text: `.
- **FR-098**: The `hf:` backend MUST accept a token window (default 512, 2,048 for EmbeddingGemma 2) and an output size; a vector cut to the output size MUST be normalised again to unit length.
- **FR-099**: When the ONNX graph expects inputs beyond the text (image, video or audio features), the backend MUST feed them empty and read the pooled sentence output.
- **FR-100**: The `hf:` backend MUST accept a batch size, 8 for EmbeddingGemma 2.
- **FR-101**: EmbeddingGemma 2 MUST be scored against potion on the full HSVH reference set, and the results posted on #114, before the MSI bundles it.
- **FR-102**: A release workflow MUST build the MSI on a Windows runner for each `vYYMMDD` tag and attach it to the GitHub release of that tag.
- **FR-103**: The release workflow MUST install the MSI it built and run the OCR self-check, an index and a search, and fail the release if any step fails.
- **FR-104**: The MSI version MUST derive from the release tag, as the wheel version does, never from a version string written by hand.
- **FR-105**: The documentation MUST have a Windows installation page that covers the download, the install, the first index and search, the MCP client configuration, the model folder, the offline mode and `fetch-models`.

### Key Entities

- **Installer**: one MSI per release version; per user; holds the program, its runtime, the models and their licences.
- **Model folder**: a folder of models in the layout both backends read; the bundled one by default for the installed product.
- **Bundled model**: a model shipped in the MSI with its licence: potion (default) and EmbeddingGemma 2.
- **Offline mode**: a setting that forbids downloads and turns a missing model into an immediate, named error.
- **`hf:` options**: ONNX file, query and passage prompts, token window, output size and batch size of a Hugging Face ONNX model.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On a clean Windows VM with the network off, a standard user goes from the downloaded MSI to a first search result in under 10 minutes, with no other download or install.
- **SC-002**: Zero network connections are attempted during install, index, search and MCP use of the installed product with its default settings.
- **SC-003**: A missing model in offline mode fails in under 5 seconds, and the message names both the model and the folder.
- **SC-004**: The MSI, with both models, is under 1 GB to download.
- **SC-005**: Every release tag after this feature carries an MSI, built and checked by the workflow, with no manual step.
- **SC-006**: On the full HSVH reference set, EmbeddingGemma 2 fails no more often than potion in vector mode.

## Assumptions

- The first MSI is not code-signed. Users may see a SmartScreen warning, and a machine with AppLocker rules on unsigned programs may block it; the Windows page says so. Signing, which needs a certificate and a release secret, is a follow-up decided on #114.
- Windows 10 or 11 on x86-64 only; ARM64 Windows is out of scope.
- Briefcase stays the packaging tool, as the spike decided; Nuitka plus WiX is the fallback only if a requirement above cannot be met with it.
- The wheelhouse ZIP for teams that import packages into their own repository is optional and out of scope here.
- EmbeddingGemma 300m is not bundled: its Gemma Terms of Use would need a licence dialog. The benchmark comment on #114 holds the choice of EmbeddingGemma 2.
- Background indexing from #112 makes the slower EmbeddingGemma 2 usable through `mcp --index`.
- The Windows CI of #111 lands first, so the code paths the installer runs are tested on Windows before they are packaged.
