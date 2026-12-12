# Research: Questions File Lifecycle

## R1 - Writing multi-document YAML without losing comments

- **Decision**: read with `yaml.safe_load_all`, split the raw text into document blocks, and rewrite only the blocks whose parsed record changed. Comment-only blocks are kept verbatim at their position.
- **Rationale**: comments are how a question is set aside; a full `safe_dump_all` would delete them. PyYAML cannot emit comments, and no new dependency is wanted.
- **Alternatives considered**: `ruamel.yaml` (a new runtime dependency, rejected); full re-dump (loses commented questions, rejected); `skip: true` instead of comments (a schema field the user did not want).

## R2 - The question hash

- **Decision**: `hash` is the first 12 hex characters of SHA-256 over a NUL-joined list: the normalized question, then the sorted normalized quote texts. The normalization is the existing `quotes.normalize` (case-fold and collapse whitespace).
- **Rationale**: the existing code already uses truncated SHA-256 for ids and split digests; normalization makes cosmetic edits free; sorting quotes means reordering evidence does not invalidate the record.
- **Alternatives considered**: CRC32 (weaker, but the name the user first used); hashing the raw text (a trailing space triggers a regrade); including `answer`, `split`, `page` or `grades` (the user excluded them: grades would make human review invalidate evidence, split would move questions).

## R3 - Resolving a quote when `page` is absent

- **Decision**: group chunks by page when a page is given. When it is absent, match the quote against every chunk and put all matching chunks in one group. The stale check reads every page body once and considers the quote stale only when no page holds it.
- **Rationale**: a question file belongs to one knowledge base, so a quote without a page can still be found. One group keeps the "passage found if any holder is retrieved" metric.
- **Alternatives considered**: requiring a page (the user made it optional); one group per matching page (would count one passage several times); refusing ambiguous quotes (loses the question for no benefit).

## R4 - Grading channels

- **Decision**: `grades` is a mapping from channel name to grade 0-2. Known channels are `agent` and `human`. The effective grade is `human` when present, else `agent`; `--grades` forces a channel. Reports record the channel used.
- **Rationale**: hybrid grading follows the lifecycle (agent first, human review later), and keeping both preserves review work and agreement analysis.
- **Alternatives considered**: one `grade` plus `graded_by` (loses the other channel); two fixed keys (less extensible); a list of graded entries (verbose).

## R5 - Split prescription

- **Decision**: reuse `assign_split(key, dev_share, seed)` from `validation.py`, keyed on the first evidence page, else the record id. Defaults are `DEV_SHARE` (0.3) and seed 0, overridable with `--dev-share` and `--seed`. Only a missing split is assigned; an existing one is never moved.
- **Rationale**: hashing a page keeps all questions of a page in one split (no leakage), and persisting the result keeps `--split test` stable across runs.
- **Alternatives considered**: keying on question text (an edit moves the split); recomputing every time (the user wants it recorded per question); storing the prescription in the file (the envelope was dropped).

## R6 - Ids

- **Decision**: `q-` followed by 12 hex characters of `uuid4`, generated when missing and persisted.
- **Rationale**: it is the stable fallback for the split key and the identity in result files. Content-derived ids move when a question is edited.
- **Alternatives considered**: a content hash (rejected, unstable under edits); no id (loses the split fallback and the item identity).

## R7 - Migrating existing files

- **Decision**: a one-off `scripts/migrate_questions_and_answers.py` with a private legacy reader. It keeps ids, splits, pages and quotes, maps the legacy `grade` to `--channel human|agent` (default `agent`), computes the hash, drops the envelope and writes the new stream. It refuses a version 1 file and changes nothing on a second run.
- **Rationale**: the runtime drops the legacy reader, so the migration must carry its own; the live sets record judge steps and only sampled human audit, so `agent` is the honest default.
- **Alternatives considered**: keeping the legacy reader forever (contradicts the user's decision); migrating by hand (four files, 1,700 questions); dropping the old evidence (loses all grading).

## R8 - Corpus

- **Decision**: no field. `evaluate-retrieval` and `evaluate-campaign` use `Path(pages).name` for `ValidationSet.corpus` and result names.
- **Rationale**: one knowledge base is one corpus; the folder is the only stable name.
- **Alternatives considered**: the file name (always `.questions-and-answers.yaml`, useless); a CLI option (adds configuration for a label).

## R9 - Digest

- **Decision**: `ReferenceSet.digest()` hashes the canonical question records only: id, question, answer, split, and each evidence with page, quote and effective grade. `hash`, comments and order are excluded.
- **Rationale**: the digest identifies a question set that gives the same scores, independent of where the file lives and of derived metadata.
- **Alternatives considered**: keeping the envelope in the digest (it no longer exists); including `hash` (derived, redundant).

## R10 - Strata in memory

- **Decision**: the question record has no `stratum`. `quotes.resolve` builds `Item(stratum="skos")`, and the existing per-stratum machinery and `--strata` option stay for `validation.json` runs.
- **Rationale**: `ValidationSet.Item` still requires a stratum, and the work-folder pipeline still uses real strata; forcing `skos` keeps both paths working.
- **Alternatives considered**: making `Item.stratum` optional (touches the whole evaluation code); removing `--strata` (breaks the work-folder path).
