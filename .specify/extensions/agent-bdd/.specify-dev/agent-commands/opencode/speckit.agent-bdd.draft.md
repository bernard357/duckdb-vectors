---
description: Draft one feature file per user story from a spec.md, tagged @FR-xxx
---


<!-- Extension: agent-bdd -->
<!-- Config: .specify/extensions/agent-bdd/ -->
<!-- Generated from skills/gherkin-from-spec-kit/SKILL.md by the pytest-agent-bdd extension build. Do not edit: regenerate. -->

## User Input

```text
$ARGUMENTS
```

$ARGUMENTS is the `spec.md` file or the feature directory to draft from. When
empty, resolve the active feature directory from `.specify/feature.json`.
The mapping reference of this skill lives at `.specify/extensions/agent-bdd/references/spec-kit-template.md`.

# Gherkin from Spec Kit

Turn `spec.md` into draft feature files. The spec is the source of behaviour; you are a
drafter, not an author: everything you write must trace to a line of the spec, and what the
spec leaves unclear stays unclear.

Read `.specify/extensions/agent-bdd/references/spec-kit-template.md` first: it records the anchors of the real Spec Kit
template and how the shape varies.

## Steps

1. Locate the spec: prefer `specs/NNN-<short-name>/spec.md`; consult `.specify/feature.json`
   for the active feature directory. If several `specs/` folders exist, ask which one.
2. Read the whole `spec.md`. Take `plan.md` and `tasks.md` from the same folder as context
   for names and scope only — never as a source of behaviour.
3. For each `### User Story N - <Title> (Priority: PN)`, plan one feature file in
   `features/` named after the story (kebab-case):
   - `Feature:` title: the story's own title, phrased as what the contract guarantees.
   - One `Scenario:` per numbered **Given**/**When**/**Then** acceptance item, split so that
     each initial-state clause is a `Given`, each action a `When`, and each outcome clause a
     `Then` (continue with `And`).
   - Carry quoted message texts, field values and tool names over verbatim.
4. Tag for traceability:
   - Name every scenario after its acceptance item, not after the requirement id.
   - Tag each scenario with the `@FR-xxx` ids it references — inline `[FR-xxx]` markers in the
     item first, otherwise the requirements the item's outcome states.
   - A requirement no scenario covers goes into the report at the end, not into a guessed
     scenario.
5. Edge Cases bullets: draft one only where the spec states expected behaviour. Others become
   `# TODO` comment lines under the `Feature:` block of the file they belong to.
6. Never guess: anywhere a `[NEEDS CLARIFICATION: <question>]` marker governs a scenario or
   edge case, draft nothing for it. Leave a comment on the closest file:
   `# TODO [NEEDS CLARIFICATION: <question>] — not drafted. Clarify, then redraft.`
7. Reuse existing step wording before coining new phrasing: grep the project for
   `@given(`, `@when(`, `@then(` (pytest-bdd) and for the built-in steps of pytest-agent-bdd
   (`When I ask "<text>"`, `Then the agent should invoke the "<tool>" tool`,
   `Then the response should mention "<text>"`, `Given the agent input field "<key>" is
   "<value>"`, ordering and budget steps). Where the project is a pytest-agent-bdd world,
   phrase outcomes so they map onto those steps.
8. Write each file with the header, then the feature block:
   ```gherkin
   # Source: specs/001-example/spec.md
   @agent_bdd
   Feature: ...
   ```
   Keep scenario order as in the spec. Do not touch any file under `specs/`.
9. Report at the end: files drafted, scenarios per file, `FR-xxx` ids left uncovered, `# TODO`
   comments left, and any spec area you could not anchor (free-form layout, unfamiliar preset).
   Suggest the `speckit.agent-bdd.scaffold` command next.

## Rules

- Under a free-form spec (lean preset, project overrides): collect `FR-xxx` ids and
  Given/When/Then phrases wherever they appear; draft only what is unambiguous; say what you
  could not anchor instead of imposing structure.
- A spec area marked for deletion or replaced by `/speckit.clarify` must be redrafted, not
  patched from memory.
- One story, one file: never merge stories, never split one story across files.
- No new behaviour: no budgets, retries or pass-rate steps the spec did not ask for.
  The contract grows in review, not in the draft.