---
description: Report unbound Gherkin steps, scaffold failing stubs, register @FR tags
---


<!-- Extension: agent-bdd -->
<!-- Config: .specify/extensions/agent-bdd/ -->
<!-- Generated from skills/gherkin-scaffold-steps/SKILL.md by the pytest-agent-bdd extension build. Do not edit: regenerate. -->

## User Input

```text
$ARGUMENTS
```

$ARGUMENTS lists the feature files to bind. When empty, take the files drafted
most recently by the `speckit.agent-bdd.draft` command.

# Scaffold Gherkin steps

Take feature files as they are and make the project's answer explicit: every step is either
bound to a definition or reported as missing. A stub never passes silently.

## Steps

1. Collect the feature files to bind (argument, or the ones drafted most recently by
   `speckit.agent-bdd.draft` command).
2. Extract each step's keyword and text from every scenario.
   Set aside a scenario in which no step runs the agent (`I ask "<text>"`, `the agent is run`,
   or a project step that does the same): do not scaffold it, and report it as a unit test
   candidate.
3. Resolve each step against, in order:
   - the project's own definitions: grep `@given(`, `@when(`, `@then(` and match the text
     against `parsers.parse` patterns and exact strings;
   - the built-in steps of pytest-agent-bdd — outputs (`the response should mention`), tools
     (`the agent should invoke the "<tool>" tool`), ordering, input fields, budgets, pass
     rates, judge verdicts.
4. Emit the binding report, one block per file:

   ```text
   features/refund-in-stages.feature — 12 steps
     bound:  12 built-in, 0 project
     missing: 0
     left as TODO by the draft: 1 (partial refunds)
     unit test candidates: 0
   ```

5. For each missing step, scaffold a stub in the test module beside the feature folder (or
   create `steps/<topic>_steps.py` and import it from the module calling `scenarios(...)`):

   ```python
   @given(parsers.parse("the order records are unavailable"))
   def order_records_unavailable() -> None:
       pytest.fail("step not implemented (features/escalation.feature)")
   ```

   A stub fails on purpose: the scenario runs red until a person decides what the step means.
   State added by a step goes on the function-scoped world fixture, never on module globals.
6. Markers: pytest-bdd turns each tag into a marker, and `--strict-markers` rejects
   unregistered ones. Register every drafted tag, two valid routes:
   - static: add `- "FR-001: spec requirement"` lines (exact tag text, dashes allowed) to
     `[tool.pytest.ini_options] markers` in `pyproject.toml`;
   - dynamic: in `conftest.py`, `pytest_configure` reads the tags from the feature files and
     calls `config.addinivalue_line("markers", ...)` — a pattern
     that keeps generated marker lines out of the project config.
   Filtering then works out of the box: `pytest -m "FR-001"`.
7. Rerun `pytest` on the touched files and show the outcome: passes, red stubs, and the
   binding report. Do not delete `# TODO [NEEDS CLARIFICATION]` comments — they are the
   draft's honest gaps, cleared only by a clarify pass and a redraft.

## Rules

- Bind before you invent: a missing step that matches an existing definition under slightly
  different wording is a redraft hint, not a new stub.
- A scenario needs an agent in the loop: a stub that calls a function, a command or a tool
  directly is the sign of a unit test.
- Never implement behaviour: the stub fails, and the person decides what the step asserts.
- Leave the feature files untouched; only the report, the stubs and the marker lines change.