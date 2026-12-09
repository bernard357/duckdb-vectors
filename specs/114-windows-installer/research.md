# Research: An all-inclusive Windows installer that runs offline

Inputs: the spike of 2026-12-09 (comment on #114), the benchmark comment on #114, fastembed 0.9.0, huggingface_hub 1.33.0, onnxruntime 1.31/1.32, Briefcase 0.4.7.

## R1. Packaging tool

- **Decision**: Briefcase, MSI target, `system_installer = false` (per user).
- **Rationale**: the spike built a 134 MB MSI on `windows-latest` in about 4 minutes; it installed per user (`MSIINSTALLPERUSER = 1`) and ran onnxruntime, OCR, index and search unchanged.
- **Alternatives considered**: Nuitka plus WiX (30 to 60+ minute builds, dynamic imports to check), a self-extracting `.exe` (unpacks about 1 GB at each MCP launch, antivirus trouble). Both kept as fallbacks only.

## R2. One model folder for both backends

- **Decision**: the model folder is a Hugging Face hub cache (`models--org--name/snapshots/...`). fastembed gets it as `cache_dir` with `local_files_only` in offline mode; the `huggingface:` backend gets it as `cache_dir` of `snapshot_download`, with `local_files_only` in offline mode.
- **Rationale**: fastembed 0.9 already downloads through `huggingface_hub` into `cache_dir` and honours `local_files_only` and `HF_HUB_OFFLINE`; one layout serves both, and `fetch-models` only has to call the backend's own download once.
- **Alternatives considered**: a flat folder per model (needs a loader per backend and breaks fastembed's lookup); `FASTEMBED_CACHE_PATH` plus `HF_HUB_CACHE` set separately (two settings for users to keep in step).

## R3. Offline mode

- **Decision**: `embeddings.offline` in the manifest and `DUCKDB_VECTORS_OFFLINE`; when on, both backends pass `local_files_only=True`, so neither library opens a connection; the package does not change `HF_HUB_OFFLINE`, which would leak into the rest of the process. A lookup failure is caught and raised again as one `ModelNotAvailableError` naming the model and the folder, and the first missing file when a snapshot is partial.
- **Rationale**: the error of each library differs and some only fail after network retries; one error type gives the immediate, named message of FR-093.
- **Alternatives considered**: relying on `HF_HUB_OFFLINE` alone (fastembed's message names a tar file, not the model, and the folder is not shown).

## R4. EmbeddingGemma 2 options

- **Decision**: extend `HuggingFaceEmbedder` with keyword options `onnx_file`, `query_prompt`, `passage_prompt`, `max_length`, `dimensions`, `batch_size`, and a catalogue `_KNOWN_MODELS` in `embedders/huggingface.py` that fills them for `onnx-community/embeddinggemma-2-ONNX` (`onnx/model_quantized.onnx`, the two prompts, 2,048, 256, 8). A user writes only `huggingface:onnx-community/embeddinggemma-2-ONNX`.
- **Rationale**: mirrors `_PROMPTS` and `_KNOWN_DIMENSIONS` in `embedders/fastembed.py`; no new manifest keys for model internals; the benchmark prototype in `tmp/embedder-2k/bench_backends.py` already proved each step.
- **Alternatives considered**: a new `gemma:` prefix (duplicates the loader); manifest keys for each option (a surface users would have to get right for one model).
- **Download**: with `onnx_file` set, `allow_patterns` becomes that file, `<file>_data*` and the tokenizer and config JSON files, instead of `onnx/*` (about 0.33 GB instead of about 7 GB).
- **Extra inputs**: any graph input named `*_features` that is not a text input gets a zero tensor of shape `(0, width)`, width read from the graph, as the loader already does for decoder caches; the pooled `sentence_embedding` output is already preferred.

## R5. Executable name and PATH

- **Decision**: name the Briefcase app `duckdb-vectors-app`, not `duckdb-vectors` (its module would shadow `duckdb_vectors`), and copy its executable to `duckdb-vectors.exe` in the app folder between `briefcase build` and `briefcase package`. The Briefcase stub reads the module to run from its version resources, not its file name, so the copy runs the same app. Briefcase's own MSI template already adds the install folder to the user's `PATH` for a per-user console app, so no template override is needed.
- **Rationale**: users and MCP clients call `duckdb-vectors` by name, and a `.cmd` shim does not start from MCP clients that spawn without a shell.
- **Alternatives considered**: a `.cmd` shim (fails for shell-less spawns); documenting the full path to `dvspike.exe` (fragile, names a spike).
- **Alternatives considered**: a `.cmd` shim (fails for shell-less spawns); documenting the full path to `duckdb-vectors-app.exe`; overriding the WiX template (more to maintain across Briefcase releases).

## R6. Visual C++ runtime

- **Decision**: `scripts/prepare_windows_bundle.py` copies `msvcp140*.dll`, `vcruntime140*.dll`, `concrt140.dll` and `vcomp140.dll` from the build machine's `System32` into the app folder when the folder lacks them, and fails if `msvcp140.dll` is still missing. Copying the whole set is simpler than reading the DLL imports of each extension module, and costs about 1 MB.
- **Rationale**: the Python runtime of Briefcase ships `vcruntime140.dll` and `vcruntime140_1.dll`, but not `msvcp140.dll`; DLLs placed next to the program load before any system copy, which removes the conflict the user hit.
- **Alternatives considered**: chaining the VC++ redistributable installer (needs admin rights, breaks FR-085).
- **To verify**: on a clean VM without the redistributable (the GitHub runner has it preinstalled).

## R7. Models inside the MSI

- **Decision**: the release workflow runs `duckdb-vectors fetch-models` for both models into `models/` inside the app's source package before `briefcase package`; the frozen entry point sets the model folder to that `models/` folder and the offline mode on, unless the user set either (FR-094). Each model's licence file is fetched with it.
- **Rationale**: Briefcase copies the source package as is; resolving relative to the entry point works wherever the user installs.
- **Alternatives considered**: a separate model download step at first run (breaks offline use); an MSI component outside the app folder (more WiX to maintain).

## R8. MSI version

- **Decision**: map the tag `vYYMMDD` to `YY.MM.DD` (`v261209` becomes `26.12.9`) and pass it with `briefcase package -C version=...`.
- **Rationale**: MSI product versions cap the major part at 255, so `261209` is not a valid MSI version; `YY.MM.DD` stays ordered and traceable to the tag.
- **Alternatives considered**: a fixed `0.0.x` (not traceable, breaks upgrades).

## R9. Release workflow

- **Decision**: a new `.github/workflows/deploy-windows.yml`, triggered by `v*` tags and by hand, that builds the wheel, fetches the models, packages, installs per user, runs the self-check, index and search, and uploads the MSI to the release with `gh release upload`. The spike workflow is removed.
- **Rationale**: keeps PyPI publishing (`deploy-pypi.yml`) unchanged; attaching to the release avoids the artifact storage allowance.
- **Alternatives considered**: adding a job to `deploy-pypi.yml` (a slow Windows job would hold up PyPI).

## R10. Command name

- **Decision**: `duckdb-vectors fetch-models MODEL [MODEL ...] --to DIR`, a flat command in `cli/manage.py`.
- **Rationale**: the CLI is one flat list of commands (#98); a `models` group would be the only nested one. The issue named `models fetch` only as an example.
- **Alternatives considered**: a `models` Typer group with `fetch` (breaks the flat list).
