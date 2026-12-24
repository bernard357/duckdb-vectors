---
description: Report FR-xxx requirements no test or scenario cites, and orphan citations
---


<!-- Extension: agent-bdd -->
<!-- Config: .specify/extensions/agent-bdd/ -->
<!-- Generated from skills/gherkin-verify-coverage/SKILL.md by the pytest-agent-bdd extension build. Do not edit: regenerate. -->

## User Input

```text
$ARGUMENTS
```

$ARGUMENTS is the `spec.md` file or the feature directory, then optionally the
feature files and the unit tests to check. When empty, resolve the active feature
directory from `.specify/feature.json` and check `features/` and `tests/`.

# Verify requirement coverage

Tell the team, exactly, which requirements of the spec nothing checks any more, and which
citations point at nothing. The answer comes from a script, not from reading: tags and marks
make coverage a set difference, so never estimate it.

Two kinds of evidence count. A scenario cites a requirement with an `@FR-xxx` tag: it is for
the behaviour of an agent. A unit test cites it with a mark that names the folder of the spec,
because every spec numbers its requirements from 1:

```python
@pytest.mark.requirement("001-order-status", "FR-003")
def test_the_status_is_stored(): ...
```

## Steps

1. Locate the spec: prefer `specs/NNN-<short-name>/spec.md`; consult `.specify/feature.json`
   for the active feature directory. If several `specs/` folders exist, ask which one.
2. Locate the feature files, `features/` by default, and the unit tests, `tests/` by default,
   or the files or folders the user named.
3. Run the check from the project root, with the environment where pytest-agent-bdd is
   installed:

   ```shell
   $ python -m pytest_agent_bdd.spec_coverage specs/NNN-<short-name>/spec.md features/ --tests tests/
   ```

   It prints one block per verdict and exits with 0 when nothing is missing, 1 on a gap,
   2 on a missing input. If the module is not found, say that pytest-agent-bdd must be
   installed in the project, and stop: do not compute the coverage by hand. If `--tests` is
   refused, the installed release is older: run without it, and say that requirements checked
   by unit tests show as uncovered.
4. Show the report as printed, then explain each gap:
   - **uncovered** — the spec defines the requirement and nothing cites it. First look for a
     unit test that already checks it: the fix is then a mark on that test, never a scenario.
     When none does, say which kind it is. A deterministic requirement needs a unit test. Only
     a requirement about what the agent does needs a scenario, from a redraft of the spec,
     never written here: name the user story or acceptance item that mentions the id, if any.
     A requirement too vague for either is a gap in the spec, so point to `/speckit.clarify`.
   - **awaiting clarification** — the definition still carries `[NEEDS CLARIFICATION]`, so
     no scenario may exist yet. It is not a failure; it clears after a clarify pass and a
     redraft.
   - **orphan tags** — a scenario or a test cites an id the spec does not define. Either it is
     a typo, or the requirement was renumbered or removed by a clarify pass. Ask which, and
     list the scenarios and the tests that cite it.
   - **unreadable files** — a feature file or a test file does not parse, so its tags are not
     counted and the requirements it covers may show as uncovered. Quote the line and the
     reason, and point to the fix: a frequent one is a tag placed under its `Scenario:`
     line instead of above it.
5. End with one verdict line: `coverage: complete` when the check exits with 0, otherwise
   `coverage: N uncovered, M orphan tags, K unreadable files` and the next step for each.

## Rules

- Report, do not repair: never write, retag, mark or delete a scenario or a test from this
  check.
- Never propose a scenario to close a gap that a unit test can close.
- Coverage means a citation, not a meaning: a check that asserts the right behaviour without
  the tag or the mark is uncovered until it has one, and a cited requirement counts even if
  the check asserts little. Review the assertions in a scenario review, not here.
- A tag on a `Feature:`, a `Rule:` or an `Examples:` block covers every scenario below it.
- Success criteria (`SC-xxx`) are product outcomes: they are not checked.