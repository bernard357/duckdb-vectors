---
description: Report FR-xxx requirements no scenario tags, and tags with no requirement
---


<!-- Extension: agent-bdd -->
<!-- Config: .specify/extensions/agent-bdd/ -->
<!-- Generated from skills/gherkin-verify-coverage/SKILL.md by the pytest-agent-bdd extension build. Do not edit: regenerate. -->

## User Input

```text
$ARGUMENTS
```

$ARGUMENTS is the `spec.md` file or the feature directory, then optionally the
feature files or folder to check. When empty, resolve the active feature directory
from `.specify/feature.json` and check `features/`.

# Verify requirement coverage

Tell the team, exactly, which requirements of the spec no scenario covers any more, and
which tags point at nothing. The answer comes from a script, not from reading: `@FR-xxx`
tags make coverage a set difference, so never estimate it.

## Steps

1. Locate the spec: prefer `specs/NNN-<short-name>/spec.md`; consult `.specify/feature.json`
   for the active feature directory. If several `specs/` folders exist, ask which one.
2. Locate the feature files: `features/` by default, or the files or folder the user named.
3. Run the check from the project root, with the environment where pytest-agent-bdd is
   installed:

   ```shell
   $ python -m pytest_agent_bdd.spec_coverage specs/NNN-<short-name>/spec.md features/
   ```

   It prints one block per verdict and exits with 0 when nothing is missing, 1 on a gap,
   2 on a missing input. If the module is not found, say that pytest-agent-bdd must be
   installed in the project, and stop: do not compute the coverage by hand.
4. Show the report as printed, then explain each gap:
   - **uncovered** — the spec defines the requirement and no scenario carries its tag. The
     fix is a redraft from the spec, never a scenario written here: name the user story
     or acceptance item that mentions the id, if any. A requirement that no acceptance
     item mentions is a gap in the spec itself, so point to `/speckit.clarify`.
   - **awaiting clarification** — the definition still carries `[NEEDS CLARIFICATION]`, so
     no scenario may exist yet. It is not a failure; it clears after a clarify pass and a
     redraft.
   - **orphan tags** — a scenario tags an id the spec does not define. Either the tag is a
     typo, or the requirement was renumbered or removed by a clarify pass. Ask which, and
     list the scenarios that carry it.
5. End with one verdict line: `coverage: complete` when the check exits with 0, otherwise
   `coverage: N uncovered, M orphan tags` and the next step for each.

## Rules

- Report, do not repair: never write, retag or delete a scenario from this check.
- Coverage means a tag, not a meaning: a scenario that asserts the right behaviour without
  the tag is uncovered until it is tagged, and a tagged scenario counts even if it
  asserts little. Review the assertions in a scenario review, not here.
- A tag on a `Feature:`, a `Rule:` or an `Examples:` block covers every scenario below it.
- Success criteria (`SC-xxx`) are product outcomes, not agent behaviour: they are not
  checked.