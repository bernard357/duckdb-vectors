# Convergence report: 141-repository-as-corpus

Snapshot written by `python -m scripts.converge`; re-run it after a
change. The spec is the intent, the code and the documentation are
the evidence.

**Verdict**: 12 open

| Metric | Value |
| --- | --- |
| Spec | `specs/141-repository-as-corpus/spec.md` |
| Requirements (FR) | 15 |
| Success criteria (SC) | 7 |
| Scenarios scanned | 186 |
| Scenarios sourced from this spec | 6 |
| Findings | 12 |
| Accepted | 0 |

## Findings

| ID | Gap type | Severity | Authority | Source | Evidence | Target | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `COV-SHARED-FR-001` | partial | LOW | spec | FR-001 | tagged only by feature files whose Source does not name this spec | features/ (add a Source line or a scoped scenario) | open |
| `COV-SHARED-FR-002` | partial | LOW | spec | FR-002 | tagged only by feature files whose Source does not name this spec | features/ (add a Source line or a scoped scenario) | open |
| `COV-SHARED-FR-005` | partial | LOW | spec | FR-005 | tagged only by feature files whose Source does not name this spec | features/ (add a Source line or a scoped scenario) | open |
| `COV-SHARED-FR-010` | partial | LOW | spec | FR-010 | tagged only by feature files whose Source does not name this spec | features/ (add a Source line or a scoped scenario) | open |
| `COV-SHARED-FR-011` | partial | LOW | spec | FR-011 | tagged only by feature files whose Source does not name this spec | features/ (add a Source line or a scoped scenario) | open |
| `COV-SHARED-FR-012` | partial | LOW | spec | FR-012 | tagged only by feature files whose Source does not name this spec | features/ (add a Source line or a scoped scenario) | open |
| `COV-SHARED-FR-013` | partial | LOW | spec | FR-013 | tagged only by feature files whose Source does not name this spec | features/ (add a Source line or a scoped scenario) | open |
| `COV-SHARED-FR-014` | partial | LOW | spec | FR-014 | tagged only by feature files whose Source does not name this spec | features/ (add a Source line or a scoped scenario) | open |
| `COV-SHARED-FR-015` | partial | LOW | spec | FR-015 | tagged only by feature files whose Source does not name this spec | features/ (add a Source line or a scoped scenario) | open |
| `GEN-CLI-MISSING-report` | missing | MEDIUM | code | cli:report | the command exists but has no `### report` section | documentation/cli-reference.md | open |
| `GEN-CLI-DUPLICATE-generate-questions` | partial | LOW | code | docs:generate-questions | `### generate-questions` appears 2 times | documentation/cli-reference.md | open |
| `GEN-CLI-COUNT` | contradicts | MEDIUM | code | documentation/cli-reference.md | the description claims 20 commands, the CLI registers 32 | documentation/cli-reference.md | open |

## Accepted

None. Add `- <ID> -- <reason>` here to keep a finding accepted on the next run.
