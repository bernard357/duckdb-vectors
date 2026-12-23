# Convergence report: 170-mcp-data-surface

Snapshot written by `python -m scripts.converge`; re-run it after a
change. The spec is the intent, the code and the documentation are
the evidence.

**Verdict**: converged

| Metric | Value |
| --- | --- |
| Spec | `specs/170-mcp-data-surface/spec.md` |
| Requirements (FR) | 29 |
| Success criteria (SC) | 8 |
| Scenarios scanned | 243 |
| Scenarios sourced from this spec | 42 |
| Findings | 4 |
| Accepted | 4 |

## Findings

| ID | Gap type | Severity | Authority | Source | Evidence | Target | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `COV-SHARED-FR-026` | partial | LOW | spec | FR-026 | tagged only by feature files whose Source does not name this spec | features/ (add a Source line or a scoped scenario) | accepted |
| `COV-SHARED-FR-027` | partial | LOW | spec | FR-027 | tagged only by feature files whose Source does not name this spec | features/ (add a Source line or a scoped scenario) | accepted |
| `COV-SHARED-FR-028` | partial | LOW | spec | FR-028 | tagged only by feature files whose Source does not name this spec | features/ (add a Source line or a scoped scenario) | accepted |
| `COV-SHARED-FR-029` | partial | LOW | spec | FR-029 | tagged only by feature files whose Source does not name this spec | features/ (add a Source line or a scoped scenario) | accepted |

## Accepted

- COV-SHARED-FR-026 -- no user story mentions it; `tests/test_duckdb_vectors_mcp_server.py` checks the list of tools and that no text names a removed one, and the scenarios of #159 run `cluster` and `clusters` unchanged
- COV-SHARED-FR-027 -- no user story mentions it; `tests/test_duckdb_vectors_mcp_server.py` checks the structured content and the annotations of every tool
- COV-SHARED-FR-028 -- no user story mentions it; `tests/test_duckdb_vectors_mcp_server.py` checks that no tool runs SQL
- COV-SHARED-FR-029 -- about documentation, which `tests/test_scripts_docs_examples_check.py` compares with the tools of the server
