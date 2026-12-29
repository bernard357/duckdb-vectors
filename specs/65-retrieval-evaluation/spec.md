# Feature Specification: Retrieval Evaluation

**Feature Branch**: `65-retrieval-evaluation`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #65 (primary), #64 (measurement needs); releases v261119 … v261130; `documentation/evaluate-retrieval-procedure.md`, `specs/108-section-attributes/metainformation-evaluation-procedure.md`, `specs/64-tagged-retrieval/reproduce-tagged-retrieval-procedure.md`

## User Scenarios & Testing

### User Story 1 - Measure retrieval on your own queries (Priority: P1)

`evaluate-retrieval` scores retrieval with and without the manifest's tags, on judged questions, writing results to `results/` in the work folder and recording the git state when the base is a work tree; `--split dev|test|all` chooses the frozen set.

**Why this priority**: The ladder's second rung: you cannot fix retrieval you have not measured on your own corpus.

**Independent Test**: Build a question set, run the workflow end to end with `--model fake`; scores land in `results/` with zero cost.

**Acceptance Scenarios**:

1. **Given** a split frozen by page with a digest, **When** `evaluate-retrieval` runs twice, **Then** identical splits and comparable scores.
2. **Given** `--force` on `split-questions`, **When** applied, **Then** earlier test results are voided explicitly, not silently.

---

### User Story 2 - Build a trustworthy question set (Priority: P2)

The workflow commands: `generate-questions` (single-passage `--local N` and near-duplicate `--contextual N` mining, `--min-words` 60, `--seed`), `import-questions FILE` (real questions), `pool-passages` (top passages of several systems per question, `--system` repeatable, `--depth` 20), `judge-passages` (model grades 0/1/2, batch-aware).

**Why this priority**: Questions written from one passage alone, with a single golden chunk, produced the misleading first-round numbers (v261119 rework) — the pipeline is the lesson.

**Independent Test**: Regenerate a set with the same seed; identical questions.

---

### User Story 3 - Audit the judge (Priority: P3)

`audit-judge` writes a blind sheet of graded passages for a human (default `--size 200`) plus a key; `score-audit` reports agreement as Cohen's kappa.

**Why this priority**: An unaudited LLM judge is an uncalibrated instrument; kappa makes the judge itself measurable.

**Independent Test**: Grade a sheet, `score-audit` reports kappa against the judge's hidden grades.

---

### User Story 4 - Free-tag and condition experiments (Priority: P3)

`--free-tags` adds conditions T, H, P, TH and `TH<NAME>` from reserved keys; `--placements embedding|bm25|both`, `--index-dir` keeps one index per model and condition reused by etag, `--time-embedding` records uncached embedding time (`60-write-path-performance`'s reuse).

**Why this priority**: The pre-registered experiments behind the results workbooks.

**Independent Test**: Re-run evaluation on another split with the same `--index-dir`; only unseen chunks embed.

### Edge Cases

- Questions with no passing pooled passage are dropped and counted.
- A pack or import naming a page the folder does not have is refused.
- Interrupted judging resumes by re-running (batch contract, status 3).

## Requirements

### Functional Requirements

- **FR-001**: System MUST freeze dev/test splits by page with a printed digest.
- **FR-002**: System MUST support LLM judging (0/1/2) with a human blind audit and kappa scoring.
- **FR-003**: `evaluate-retrieval` MUST compare tagged vs untagged conditions per stratum and k.
- **FR-004**: Re-runs MUST reuse kept indexes by etag (`--index-dir`).
- **FR-005**: The whole path MUST run offline with `--model fake` at no cost.

### Key Entities

- **Question set**: local + contextual generated + imported questions, with reference answers.
- **Golden judgment**: pooled passages graded 0/1/2, human-audited.
- **Result file**: scores per condition, stratum and k, in the work folder.

## Success Criteria

### Measurable Outcomes

- **SC-001**: Tag decisions on a real corpus rest on pre-registered runs, not intuition (four-corpora results workbook).
- **SC-002**: Judge-human agreement is reported as a number before results are trusted.

## Assumptions

- Public-benchmark reproduction (Anthropic code sets, LegalBench-RAG) uses context packs under `fixtures/benchmarks/` with licences and checksums (#65 era).
- Statistics (paired bootstrap, McNemar) are the benchmark scripts' contract (`5-developer-toolchain`).
