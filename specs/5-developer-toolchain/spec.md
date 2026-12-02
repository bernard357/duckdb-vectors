# Feature Specification: Developer Toolchain and Repository Conventions

**Feature Branch**: `5-developer-toolchain`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #5 (primary), #3, #8, #9, #20, #21, #27, #31, #44, #67, #68, #74, #92; releases v261019 … v261130; `Makefile`, `pyproject.toml`, `AGENTS.md`, `CONTRIBUTING.md`

## User Scenarios & Testing

### User Story 1 - The Makefile is the toolbox (Priority: P1)

A new contributor runs `make setup` (prerequisites + `.venv` Python/Node toolchain) and from then on drives everything through make: `lint`, `format`, `test`, `test-wip`, `coverage`, `build`, `build-documentation`, `serve-documentation`, `prune`.

**Why this priority**: One entry point is the repo's contract with humans and agents (#5).

**Independent Test**: Clone into a clean machine; `make setup && make lint && make test` goes green without calling tools directly.

**Acceptance Scenarios**:

1. **Given** the lint pipeline, **When** `make lint` runs, **Then** ruff, ruff format, mypy, markdownlint, the documentation guards and hadolint all execute (#8).
2. **Given** CI, **When** a `wip` mark is left in `tests/`, **Then** the build fails (#92).

---

### User Story 2 - Tag-driven releases publish themselves (Priority: P2)

The version derives from the git `vYYMMDD` tag via hatch-vcs — no checked-in version string; pushing a tag publishes to PyPI through Trusted Publishing, with `CHANGES.md` as the human record (#9, #21, #74).

**Why this priority**: Release day must be one push, not a ritual.

**Independent Test**: Dry-run the pipeline: tag → build (`make build` wheel + sdist, package-only sdist) → publish config.

**Acceptance Scenarios**:

1. **Given** a pushed `vYYMMDD` tag, **When** CI completes, **Then** the distribution is on PyPI with no stored credentials.
2. **Given** `pyproject.toml`, **When** audited, **Then** SPDX `license = "MIT"` with `license-files`, Beta status, current classifiers (incl. Python 3.14) (#74).

---

### User Story 3 - Test conventions agents keep (Priority: P3)

Tests are named after the module they test (`tests/test_duckdb_vectors_config.py` ↔ `src/duckdb_vectors/config.py`, #68); work-in-progress tests carry `@pytest.mark.wip` and run through `make test-wip`; real-model tests carry the `model` marker, deselected by `make test`; helpers shared by tests, benchmarks and scripts live in `src/development/`, unshipped (#67, #31, #44).

**Why this priority**: Agents are the main contributors; conventions are how the suite stays navigable.

**Independent Test**: `make coverage` produces the HTML report and suggests `serve-coverage`; `make prune` (vulture) reports advisories.

### Edge Cases

- `make test-wip` succeeds when nothing is marked (a green no-op).
- Venv binaries are invoked directly (`.venv/bin/pytest`), never by activating.
- `fixtures/` holds passive data only; runnable examples each sit in their own `src/<example>/` (#67).

## Requirements

### Functional Requirements

- **FR-001**: All routine tasks MUST run through Makefile targets.
- **FR-002**: Lint MUST gate ruff, mypy, markdownlint, docs guards and hadolint.
- **FR-003**: The version MUST derive from the git tag (hatch-vcs), never a file.
- **FR-004**: CI MUST fail on leftover `wip` marks; `model`-marked tests MUST be opt-in.
- **FR-005**: Releases MUST record changes in `CHANGES.md` under `## Unreleased` until tagged.

### Key Entities

- **CalVer tag**: `vYYMMDD`, the only version source.
- **wip marker**: the agent's working-set signal in pytest.

## Success Criteria

### Measurable Outcomes

- **SC-001**: A cold clone reaches green `lint` + `test` with two commands.
- **SC-002**: Publishing requires only a tag push (#9).

## Assumptions

- GitHub Actions workflows carry CI (action-named, #20); Pages pipelines were pruned to one.
- Onboarding docs (CONTRIBUTING, issue/PR templates, #3) follow this toolchain's vocabulary.
- The Spec Kit process layer (#100) extends, not replaces: the constitution encodes these gates.
