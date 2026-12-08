# Research: Questions and answers that travel with the pages

All unknowns of the technical context are resolved below. Each decision names the code it builds on.

## R1. How quotes reach the scoring code

- **Decision**: resolve quotes into chunk ids before scoring, then reuse the metrics unchanged. For each question, every golden quote becomes one group of the chunk ids that match it under the current chunking, stored in `Item.alternatives`; `Item.grades` maps each matching chunk to the highest grade of the quotes it matches. `metrics.score_alternatives` already scores "share of evidence items found, where each item lists the chunks that each satisfy it", and `reciprocal_rank` and `ndcg` take the flattened groups and the grades.
- **Rationale**: `evaluate()`, `run_conditions()`, `comparisons()`, campaigns and `compare_results()` stay untouched; only the step that builds `Item`s changes. Pass@k keeps its meaning: the share of golden passages found.
- **Alternatives considered**: matching text inside `evaluate()` at search time (touches every metric and the hot loop); a new metric family (duplicates `metrics.py`).

## R2. Where the chunks come from

- **Decision**: `chunk_folder(folder, chunker_spec)` from `evaluation/support.py`, called once by `evaluate_retrieval()` and `run_campaign()` before scoring, and passed to `run_conditions()` through a new optional `chunks` argument so the folder is not cut twice.
- **Rationale**: it returns the chunks "exactly as `duckdb-vectors index` cuts them". `Chunk.text` is the text before projection: tags, contexts and prefixes are added at indexing time by the projection of the scenario, so FR-066 holds by construction.
- **Alternatives considered**: reading chunk texts back from the DuckDB index (holds the embedded text, which may carry the projection).

## R3. Normalization and the matching rule

- **Decision**: `normalize(text) = " ".join(text.casefold().split())`. A chunk matches a quote when `q in c`, or when `len(c) < len(q)` and `c in q`, with `c` and `q` normalized. Only chunks of the evidence page are tested (`Chunk.source` equals the evidence `page`).
- **Rationale**: the rule agreed in #117, with no threshold. Restricting to the evidence page keeps a quote repeated on another page from creating a false match, and makes the test cheap: a page has tens of chunks, not thousands.
- **Alternatives considered**: token overlap ratio (needs a threshold to tune); stripping Markdown markup (a chunker keeps it, so quotes taken from chunks keep it too).
- **Known risk**: a very short chunk, such as a heading line, lying inside a quote matches it. Quotes are cut at line breaks (R5), so a heading rarely lies inside one; the summary of the conversion script counts the matches by the inside rule so the risk is measured, not assumed.

## R4. Stale and unreachable questions

- **Decision**: at load time, a question is **stale** when one of its golden quotes is not in the normalized body of its page (front matter removed with `annotation.documents.split_front_matter`), or the page is missing. After resolution (R1), a question is **unreachable** when one of its golden quotes has an empty group. Both are left out of `select_items()` and listed, with counts, under `excluded` in the result file.
- **Rationale**: FR-073, FR-074 and FR-076. Stale depends on the pages only; unreachable depends on the chunking, so it is computed per run. `compare_results()` already compares two runs on their shared items, so two chunkings stay comparable like for like.
- **Alternatives considered**: dropping only the missing quote (changes the question that was judged); counting as a miss (rejected in the clarification of 2026-12-08).

## R5. Turning a graded chunk into a quote

- **Decision**: split the chunk text into sentences at `.`, `!`, `?` or `…` followed by whitespace, and at every line break. Score each run of one or two consecutive sentences by the number of distinct casefolded words of three letters or more that it shares with the reference answer; keep the best, the earliest on a tie, preferring one sentence over two on a tie. If no run shares a word, keep the first two sentences and list the quote as a fallback. A candidate that is not found in the normalized page body is skipped for the next best (a chunk with attached footnotes holds text that is not contiguous in the page).
- **Rationale**: FR-069 and FR-071: deterministic, no model, and short enough that a chunk boundary rarely cuts it. French and English text both split on these marks.
- **Alternatives considered**: whole chunk (often cut by another chunking, so unreachable); a model extracting the answer span (a model call, not deterministic).

## R6. File format and version 1 compatibility

- **Decision**: `ReferenceSet.version` becomes `Literal[1, 2]`. In version 2 an `Evidence` item holds `page`, `quote` and `grade`; in version 1 it holds `chunk` and `grade`; a validator refuses a mix and an empty quote. The canonical form of version 1 evidence stays `(chunk, grade)`, so existing digests do not change; version 2 evidence is `(page, quote, grade)` with the quote normalized. Grade-0 evidence is accepted in the file but not written by the conversion.
- **Rationale**: FR-063, FR-064, FR-079: one model and one loader; the HSVH reference set keeps its digest `92a51088…`.
- **Alternatives considered**: a separate model class (duplicates `check()`, `summary()` and the digest).

## R7. Commands and script

- **Decision**:
  - `scripts/convert_questions_and_answers.py`, run with `python -m scripts.convert_questions_and_answers`: writes the version 2 file. It reads `--from`, a version 1 file or a work folder (default: the work folder of the manifest), resolves chunk ids with the pages and chunking of `--manifest`, and writes to `--to` (default: `<pages>/.questions-and-answers.yaml`). The stale count of the summary is measured against the folder of `--to`. `--licence` is required from a work folder, and taken from the file otherwise. `--force`, `--dry-run`. The quote selection of R5 lives in the script; `evaluation/quotes.py` keeps only what evaluation needs: normalization, matching, resolution and the stale test.
  - `check-questions-and-answers`: lists the stale questions of a file (default: the one at the root of the pages) against the pages, exit 1 when any.
  - `evaluate-retrieval` gains `--reference-set`; `evaluate-campaign` makes it optional. Without it, both read `.questions-and-answers.yaml` at the root of the pages; `evaluate-retrieval` falls back to `validation.json` only when that file is missing.
- **Rationale**: converting chunk ids is a migration, needed once per store, so it belongs with the runnable commands of `scripts/` rather than in the CLI that users learn. The engineering-brain questions were judged on `tmp/kb/engineering-brain/pages/` and are written to `~/Public/engineering-brain/documentation/`, so resolving and writing take two folders. The check is named after the file it checks.
- **Alternatives considered**: a permanent `quote-reference-set` command (a CLI command for a one-off migration); a `--quotes` flag on `export-reference-set` (cannot read a version 1 file); `check-reference-set` (less clear to the user than the file name); checking staleness inside `status` (no exit status for CI).

## R8. The file is never indexed

- **Decision**: no change expected. The Markdown chunker globs page patterns, and a `.yaml` file at the root is not one, as with `.topics.yaml` (FR-040 of #110). A test covers it for this file name.
