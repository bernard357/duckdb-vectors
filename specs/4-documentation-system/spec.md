# Feature Specification: Documentation System

**Feature Branch**: `4-documentation-system`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #4 (primary), #6, #12, #13, #14, #15, #18, #22, #23, #25, #42, #43, #46, #47, #52, #53, #54, #76, #78–#97 (the docs cluster), #86; releases v261019 … v261130; the whole of `documentation/`

## User Scenarios & Testing

### User Story 1 - Every fact has one home, guarded (Priority: P1)

Pages are flat `documentation/{topic}-{genre}.md` files — guide, reference, workbook, procedure, primitive, stack — each with a `description`, a sidebar entry and a word budget; nine reference pages hold the facts, `_include-*.md` fragments the repeated steps; `make lint-documentation` fails on a page missing from the sidebar, without a description, over budget (600 home / 1,200 tutorials / 2,500 default, `budget:` front matter), on a "Moved to" stub, a heading sequence breaking its genre, or a stale generated `llms.txt` (#87, #91, #93–#96).

**Why this priority**: Documentation is the product's interface to agents; drift is the failure mode.

**Independent Test**: Delete a sidebar entry; `make lint` fails with that page named.

**Acceptance Scenarios**:

1. **Given** `documentation/public/llms.txt`, **When** any page description changes, **Then** it regenerates via `scripts/docs_llms_txt.py` and `--check` catches staleness in CI.
2. **Given** an anchor moved by a page split, **When** it was published before, **Then** `redirects.json` maps the old anchor and `docs_link_check.py` validates targets; live pages hold no stub sections (#96).

---

### User Story 2 - A progressive front door for newcomers (Priority: P2)

Home is a short landing page with four ways in; `fit-workbook` ("Is it for me?"), `concepts-workbook` and a self-contained `quickstart-tutorial` answer the first questions in five minutes; `make check-quickstart` runs the tutorial's code blocks (#82, #83, #89).

**Why this priority**: The evaluation journey decides adoption before any API is touched.

**Independent Test**: Follow the quickstart from an empty folder; it builds its own corpus and returns a search.

---

### User Story 3 - The site serves, links and credits itself (Priority: P3)

VitePress on GitHub Pages with verb-first foldable sidebar groups (#93), per-page "Edit on GitHub" (#47), "Was this page helpful?" footers, build-time internal link and anchor checks, and the communication kit + registration procedure carrying the adoption story to venues and catalogs (#23, #53, #54, #80, #88).

**Why this priority**: Distribution compounds; it must not rot.

**Independent Test**: `make build-documentation` fails on any dead internal link; the README points into the site, not around it.

### Edge Cases

- Absolute GitHub links to example artefacts (404 fix, #13); no relative paths out of the site root.
- `llms.txt` is generated — hand edits fail the check.
- Genre conventions (step headings `Step N: <verb> <object>`, closing `Next steps` / `See also`) are enforced, not advised (#95).

## Requirements

### Functional Requirements

- **FR-001**: Every page MUST declare `description` and respect its genre's heading sequence and word budget.
- **FR-002**: `make lint` MUST fail on structure, budget, stub, or `llms.txt` violations (`scripts/docs_structure_check.py`).
- **FR-003**: The build MUST check internal links and anchors; redirects MUST cover every retired anchor.
- **FR-004**: Shared steps MUST live in `_include-*.md` fragments, written once (#84, #90).
- **FR-005**: The developer workbook MUST state these conventions, single-sourced from here.

### Key Entities

- **Genre**: the page type naming (`{topic}-{genre}.md`) deciding structure and budget.
- **Guards**: the lint scripts plus `tests/test_docs_guards.py`.
- **Communication kit**: pitches, facts, badges, catalog fields (#80, #88).

## Success Criteria

### Measurable Outcomes

- **SC-001**: The docs cluster #78–#97 holds one fact in one page — duplicates were the defect it fixed.
- **SC-002**: CI catches structure regressions at the PR, not the reader.

## Assumptions

- Feature pages' content belongs to their feature specs; this unit owns the shape, guards and distribution.
- AGENTS.md itself was refocused on agentic instructions (#52); its Spec Kit pointer is part of #100.
