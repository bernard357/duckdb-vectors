# duckdb-vectors

Dec-05: v261205 tag pushed (Spec Kit adoption, spec retrofit, AGENTS.md CHANGES.md). pytest-agent-bdd#36 shipped `agent-bdd` extension as release asset `agent-bdd-26.12.05.zip` at `https://github.com/bernard357/pytest-agent-bdd/releases/download/agent-bdd-v26.12.05/agent-bdd-26.12.05.zip`; install with `specify extension add agent-bdd --from <url>` or `specify extension add --dev /path/to/pytest-agent-bdd/extension` (local clone, for contributors). The extension provides `speckit.agent-bdd.draft`, `speckit.agent-bdd.scaffold`, `speckit.agent-bdd.verify` (renamed from `gherkin` commands). Remaining #100 todo: the first real feature runs the Spec Kit loop through `/speckit.*` — that's a new feature, not a migration task.

## Git workflow

- Stay on the current branch: never create or switch branches unless asked. Run `make rebase` to resync with the trunk at any time.
- Do not push until the user asks; then publish with `make push`.
