# Convergence report: 190-managed-documentation

Snapshot written by `python -m scripts.converge`; re-run it after a
change. The spec is the intent, the code and the documentation are
the evidence.

**Verdict**: converged

| Metric | Value |
| --- | --- |
| Spec | `specs/190-managed-documentation/spec.md` |
| Requirements (FR) | 26 |
| Success criteria (SC) | 7 |
| Scenarios scanned | 22 |
| Scenarios sourced from this spec | 1 |
| Unit tests that cite this spec | 43 |
| Findings | 1 |
| Accepted | 1 |

## Findings

| ID | Gap type | Severity | Authority | Source | Evidence | Target | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `VOC-FR-020` | partial | LOW | spec | FR-020 | none of the top 3 pages mentions force, dry-run; closest: documentation/settings-reference.md | documentation/ (add a page or amend the requirement) | accepted |

## Accepted

- VOC-FR-020 -- `documentation/cli-reference.md` documents `--force` and `--dry-run` in the tables of `assess-topics` and `assess-skos`
