# Spec Kit `spec.md`: anchors observed in the toolkit

Fetched from `github/spec-kit` (main branch, Dec-2026): `templates/spec-template.md`,
`templates/commands/specify.md`, `presets/lean/`. This page records what the
`gherkin-from-spec-kit` skill anchors on, and where the shape varies.

## Where the spec lives

- One folder per feature: `specs/<NNN>-<short-name>/spec.md` (sequential numbering by
  default, `YYYYMMDD-HHMMSS-<short-name>` when `.specify/init-options.json` selects
  timestamp numbering).
- The active feature directory is also written to `.specify/feature.json` as
  `{"feature_directory": "specs/003-user-auth"}` — read it first when present.
- Specs are gitignored by default (working documents); extraction applies only when the
  project commits them.

## Section anchors of the core template

`templates/spec-template.md` gives this stable skeleton:

| Anchor | Shape | Use in the draft |
| --- | --- | --- |
| `# Feature Specification: [NAME]` | title line | name of the `Feature:` block |
| `## User Scenarios & Testing *(mandatory)*` | mandatory section | container of stories |
| `### User Story N - <Brief Title> (Priority: PN)` | one per story | source of the journeys: stories that share one share a `.feature` file |
| `**Why this priority**:` / `**Independent Test**:` | prose lines under each story | context only, never drafted |
| `**Acceptance Scenarios**:` | numbered list under each story | one `Scenario:` per item about the agent; the others are unit tests |
| `1. **Given** …, **When** …, **Then** …` | the scenario item form | split into Gherkin steps |
| `### Edge Cases` | bullets at the end of the section | candidate scenarios, never guessed |
| `## Requirements *(mandatory)*` | mandatory section | |
| `### Functional Requirements` | `- **FR-001**: System MUST …` | the ids used for `@FR-xxx` tags |
| `### Key Entities *(include if feature involves data)*` | bullet list | context only |
| `## Success Criteria *(mandatory)*` → `### Measurable Outcomes` | `- **SC-001**: …` | pass-rate style candidates, deferred |
| `## Assumptions` | bullet list | context only |

Identifier forms seen in practice:

- Definition: `- **FR-006**: System MUST …` (bold, in the list).
- Inline reference: `[FR-006]` inside a scenario line or elsewhere.
- Anchor on both, with the regex `[A-Z]{2,3}-\d{3}` (`FR`, `SC`; `SC` ids are not tagged).

Clarification markers:

- Form: `[NEEDS CLARIFICATION: <question>]`, at most 3 per spec (enforced by the
  `specify` command), most often inside an FR line, an Edge Case bullet or an
  Assumption.
- A spec area carrying one of these markers is never drafted — the skill leaves a
  `# TODO` comment instead.

## Variation across presets and extensions

- The `lean` preset (`presets/lean/preset.yml`) replaces the five core **commands**
  (`speckit.specify`, `plan`, `tasks`, `implement`, `constitution`) and ships **no
  template override**: it does not retemplate `spec-template.md`. Its specify is a
  short prompt that asks for "Overview, functional requirements, user scenarios,
  success criteria" without enforcing the heading skeleton.
- Consequence: under `lean`, `spec.md` may be free-form prose with no
  `### User Story N` headings and no numbered Given/When/Then items. The skill
  degrades gracefully: it still collects `FR-xxx` ids and Given/When/Then phrases
  wherever they appear, drafts what is unambiguous, and lists what it could not
  anchor instead of inventing structure.
- Template resolution is layered (project overrides, preset layers, extension layers,
  composed by `.specify/scripts/*/resolve-template.*`), so any project can deviate.
  Anchoring is therefore best-effort on headings and identifier patterns, never on
  exact full-text templates.
- `/speckit.clarify` edits `spec.md` in place (up to five questions per pass), so
  residual `[NEEDS CLARIFICATION]` markers shrink over time; re-running the draft
  after a clarify pass is the intended loop.

## Commands that produce the companion artefacts

Context only — `gherkin-from-spec-kit` reads `spec.md` as its source of behaviour:

- `templates/commands/plan.md` → `plan.md` (tech stack, research, data model).
- `templates/commands/tasks.md` → `tasks.md` (dependency-ordered phases: Setup,
  Foundational, one phase per user story, Polish).
- Checklists live in a separate file `checklists/requirements.md` next to `spec.md`,
  not embedded in it.
