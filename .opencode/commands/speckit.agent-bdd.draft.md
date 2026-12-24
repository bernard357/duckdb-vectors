---
description: Draft scenarios about the agent from a spec.md, one file per journey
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

Turn the part of `spec.md` that needs an agent into a few draft scenarios. The spec is the source
of behaviour; you are a drafter, not an author: everything you write must trace to a line of the
spec, and what the spec leaves unclear stays unclear.

Read `.specify/extensions/agent-bdd/references/spec-kit-template.md` first: it records the anchors of the real Spec Kit
template and how the shape varies.

## Steps

1. Locate the spec: prefer `specs/NNN-<short-name>/spec.md`; consult `.specify/feature.json`
   for the active feature directory. If several `specs/` folders exist, ask which one.
2. Read the whole `spec.md`. Take `plan.md` and `tasks.md` from the same folder as context
   for names and scope only — never as a source of behaviour.
3. Triage before drafting. A scenario needs an agent in the loop: when a step can call a
   function, a command or a tool directly, the check is a unit test. Sort every acceptance
   item, every `FR-xxx` and every edge case into two lists:
   - **agent behaviour** — which tools the agent calls, in which order, with which
     arguments, what it refuses, what it says, what it spends;
   - **deterministic** — parsing, validation, storage, schemas, error texts, the result of a
     command or a tool for a given input.

   Judge what is checked, not the wording. "Agents MUST be able to filter" and "When the agent
   groups twice" describe a tool: a test can call it, so they are deterministic. An item is
   about the agent when only a run of the agent can show it: a choice, an order, a refusal, a
   question to the person. Split an item that holds both: "offer a prompt that asks for
   approval" is a unit test for the prompt, and a scenario for the agent that waits.

   Draft the first list only. For the second, look in the unit tests for one that already
   checks each item, by its `requirement` mark or by what it asserts. Report the test found, a
   unit test to write, or, when a test checks only a part, that test and the part it misses.
   When the first list is empty, write no file and say so.
4. Extend before creating. Read all of `features/`, then plan the first list by journey: what
   a user gets from the agent, from the request to the answer.
   - Add a scenario to the file of the journey it belongs to. Create a file, named after the
     journey (kebab-case), only when no file describes that journey. Stories that share a
     journey share a file.
   - Skip an item that an existing scenario already checks, and name that scenario. Read its
     step definitions first: a scenario whose steps run no agent checks nothing about the
     agent, whatever its title says. Plan to replace it, and name the unit test that must keep
     what it checks today.
   - Keep the contract small enough to be read in a review: at most 7 files in `features/`,
     and 5 scenarios per file. Beyond that, ask which scenario to replace. When the folder is
     already over, add no file, count the files whose scenarios run no agent, and suggest to
     prune them first, with `review-all-features` where it is installed.
5. Show the triage and the plan (files to extend or create, scenarios to add or replace, unit
   tests found and to write), and wait for the person's choice before writing.
6. Draft what was chosen:
   - `Feature:` title: the journey, phrased as what the contract guarantees.
   - One `Scenario:` per chosen **Given**/**When**/**Then** acceptance item, split so that
     each initial-state clause is a `Given`, each action a `When`, and each outcome clause a
     `Then` (continue with `And`).
   - Carry quoted message texts, field values and tool names over verbatim.
7. Tag for traceability:
   - Name every scenario after its acceptance item, not after the requirement id.
   - Tag each scenario with the `@FR-xxx` ids it references — inline `[FR-xxx]` markers in the
     item first, otherwise the requirements the item's outcome states.
   - Put the tags on their own line, directly above the `Scenario:` line they apply to. Gherkin
     reads a tag line under `Scenario:` as a step, so the whole file stops parsing.
   - A requirement no scenario covers goes into the report at the end, not into a guessed
     scenario.
   - `FR-xxx` ids are numbered per spec. Never add a tag to a file whose `# Source:` header
     names another spec: name the requirement in a comment above the scenario instead, and
     say in the report that the coverage check will not count it.
8. Edge Cases bullets: draft one only when the triage put it in the first list and the spec
   states the expected behaviour. One about the agent without a stated behaviour becomes a
   `# TODO` comment line under the `Feature:` block of the file it belongs to. The others go
   into the report with the unit tests.
9. Never guess: anywhere a `[NEEDS CLARIFICATION: <question>]` marker governs a scenario or
   edge case, draft nothing for it. Leave a comment on the closest file:
   `# TODO [NEEDS CLARIFICATION: <question>] — not drafted. Clarify, then redraft.`
10. Reuse existing step wording before coining new phrasing: grep the project for
    `@given(`, `@when(`, `@then(` (pytest-bdd) and for the built-in steps of pytest-agent-bdd
    (`When I ask "<text>"`, `Then the agent should invoke the "<tool>" tool`,
    `Then the response should mention "<text>"`, `Given the agent input field "<key>" is
    "<value>"`, ordering and budget steps). Where the project is a pytest-agent-bdd world,
    phrase outcomes so they map onto those steps.
11. Write each file with the header, then the feature block:
    ```gherkin
    # Source: specs/001-example/spec.md
    @agent_bdd
    Feature: ...

      @FR-001 @FR-002
      Scenario: ...
        When I ask "..."
        Then ...
    ```
    Do not touch any file under `specs/`.
12. Report at the end: files created or extended, scenarios per file, unit tests found and to
    write with their `FR-xxx` ids, ids left without any check, `# TODO` comments left, and any
    spec area you could not anchor (free-form layout, unfamiliar preset).
    Suggest the `speckit.agent-bdd.scaffold` command next.

## Rules

- Under a free-form spec (lean preset, project overrides): collect `FR-xxx` ids and
  Given/When/Then phrases wherever they appear; draft only what is unambiguous; say what you
  could not anchor instead of imposing structure.
- A spec area marked for deletion or replaced by `/speckit.clarify` must be redrafted, not
  patched from memory.
- One journey, one file: never one file per user story, never a second file for a journey.
- A deterministic requirement is not a gap. Its unit test names it with
  `@pytest.mark.requirement("<spec folder>", "FR-xxx")`.
- No new behaviour: no budgets, retries or pass-rate steps the spec did not ask for.
  The contract grows in review, not in the draft.