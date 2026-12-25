# Journeys of a coding agent

Each file describes what a coding agent does with the MCP tools. A check that needs
no agent is a unit test, not a scenario.

`make test` does not run an agent: it replays the runs saved in `tests/cassettes/`.
A replay does not notice a change in the server, so record the runs again when you
change a tool, its description or the server instructions, and before each release:

```shell
make record-agents                              # every journey, about 1 USD
make record-agents RECORD_ARGS="-k approved"    # one scenario
```

This needs the `claude` command, signed in to your account. Each run gets a new
knowledge base and only the tools of the server. Read the changes of the cassettes
before you commit them.
