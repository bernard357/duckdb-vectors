# Research: Agentic memory, phase 3

Decisions behind the [plan](plan.md). "Measured" means run on 2026-12-27 with Claude Code 2.1.358, against a fake API on this computer that keeps the requests and answers an error. No model ran, and nothing was paid.

## 1. How the runner loads a skill

**Decision**: the runner copies the skill to a temporary plugin and passes its folder with `--plugin-dir`. It gives the tool `Skill` to the agent, and nothing else is loaded.

**Rationale**, measured:

| Arguments | The agent sees the skill |
| --- | --- |
| No built-in tool, as today | No |
| `--plugin-dir`, no built-in tool | No, although the session lists it |
| `--plugin-dir` and `--tools Skill` | Yes: its name and its description. The text comes when the agent opens it |

The second line is a trap: a journey recorded this way would look right, and would test nothing. The runner has to fail when the skill is not in the list of the session, or when `Skill` is not among the tools.

**Limits**: the skill appears as `kb:remember-duckdb-vectors`, with the name of the plugin. A person who copies the folder sees it without this prefix. The skills that Claude Code has built in are listed too, as for a real user.

**Alternatives considered**: `--setting-sources project` with a `.claude/skills/` folder, which would load the other settings of the project too; the text of the skill in the system prompt, which does not test whether the agent selects it.

## 2. A fair comparison with and without the skill

**Decision**: both sides have the same model, message, knowledge base and tools, `Skill` included. Only the plugin differs. Runs without the skill come first.

**Rationale**: the server already says "Keep what will matter later with `remember`: decisions, corrections, causes of failures". It may be enough. Five sessions tell it before any skill is written.

**Limit**: five runs separate "almost always" from "almost never", and nothing finer. A result such as 3 without and 4 with the skill proves no difference. It is published as it is, and the rule of SC-002 decides on the count alone.

## 3. The memory that Claude Code has of its own

**Decision**: it stays on in the recordings, as in phase 2. The skill says that what concerns the project goes to the notes of the knowledge base.

**Rationale**: measured, its instructions are in the system prompt of each session, about 3,000 characters. They ask to write files, which the runner does not allow. A real user has them too. The variable `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` takes them away: measured, no mention is left. The documentation page can name it for a person who wants one memory only.

**Alternatives considered**: record without it, which gives better numbers than a real user would get.

## 4. What the skills repeat

**Decision**: the first skill only says when to keep something and when not to. The tools give the form of a note. The second skill gives the order of the work in a few lines, and points to the prompt `tidy_memory` when the client offers it.

**Rationale**: a skill is a copy that ages apart from the server. In Claude Code, a prompt of a server is a command that a person types. So a request in plain words does not start it, and the second skill cannot only point to it.

## 5. How a wrong command is found

**Decision**: `scripts/docs_examples_check.py` also checks that each option written after a command exists for this command. It already reads the pages and the skills, and `make lint` runs it.

**Rationale**: measured with a trial on 269 commands of the pages, the README and the skills. It finds `mcp --manifest` in the search skill, the error that nobody saw. It also reports 8 options of `metainformation-evaluation-procedure.md`, in 2 examples of a page that says itself that they were removed. These two get the comment that skips an example.

## 6. How the names of tools are found

**Decision**: a unit test reads the two skills, and every name in backquotes written with an underscore has to be a tool, a prompt or a field of the server. `recall` and `remember` have none, so the test names them.

**Rationale**: a renamed tool then breaks a test, as FR-016 asks.

## 7. What the journeys cannot show

The agent of the recordings has no shell and no file tool. So "no run commits" and "writes no file by another way" hold by construction, and prove nothing about the skill. A unit test checks that the text says it. The files named in the report can be compared with the files that changed, which is a real check.
