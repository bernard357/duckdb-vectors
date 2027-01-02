# Quickstart: OpenClaw and Hermes with our MCP server

Issue [#196](https://github.com/bernard357/duckdb-vectors/issues/196), part 1. What a user does is in the [guide](../../documentation/personal-agents-guide.md).

## Versions

| Product | Version | Image |
| --- | --- | --- |
| OpenClaw | 2026.12.27 | `ghcr.io/openclaw/openclaw:2026.12.27-slim` |
| Hermes | 1.1.3 | `nousresearch/hermes-agent:v1.1.3` |

Docker Desktop on a Mac, Linux arm64, two images and one Docker volume. Our wheel was built from the checkout of 1 January 2027, with the first version of #192, which still had a tool `load_skill`, and with shorter instructions that are not committed yet. It installs in both images, with Python 3.13.

PyPI has an old Hermes, 0.19.0: do not install it from there.

## Checks without a real model, 2027-01-01

[serve_fake_model.py](../../scripts/serve_fake_model.py) takes the place of the model, in a container with no network. It logs each request, and plays scripted tool calls. These checks cost nothing.

### What the model receives on the first turn

| Configuration | Our instructions | Our tools | When to keep a note |
| --- | --- | --- | --- |
| OpenClaw, default | No. Given by `tool_describe`, cut at 2,000 characters | Names, and about 95 characters of each description | Cut |
| OpenClaw, `tools.toolSearch: false` | Yes, cut at 2,000 characters | Full definitions, with about 30 more tools of OpenClaw | Yes, in `remember` |
| Hermes, default | No | Names, and the first sentence, up to 60 characters | Cut |
| Hermes, `tools.tool_search.enabled: "off"` | No | Full definitions | Yes, in `remember` |
| Skill installed, OpenClaw | No change | No change | Only the name of the skill |
| Skill installed, Hermes | No change | No change | The first 60 characters of its description |
| Rule in `AGENTS.md`, both agents, default | No change | No change | Yes, in our words |

So neither the wording of the server (#192) nor an installed skill reaches the model in full by default, and the guide asks for a rule in `AGENTS.md`. The cut of OpenClaw counts the title and the description of the manifest.

The documentation of OpenClaw says that MCP tools under 8,192 bytes are sent in full. Our list took 6,947 bytes with `load_skill`, or 5,935 without it, and was hidden all the same. We did not find why.

### One memory for two agents

| Check | Result |
| --- | --- |
| Each agent writes 6 notes at the same time, as user 1000 | 12 notes, no error |
| Each agent calls `recall`, then `search` | Both find the 12 notes and the document |
| OpenClaw as root, Hermes with its own user | Hermes writes nothing: it may not write in the files of root |
| A server that does not start | OpenClaw answers as usual, and says nothing |

### The guide in the official images, 2027-01-02

The images of the guide, with their own start script and their own user, and a package built from the commit `748842d`. Scripted calls again, with the default search of tools.

| Check | Result |
| --- | --- |
| OpenClaw, user 1000, writes a note, recalls it and searches | Works |
| Hermes with `HERMES_UID=1000`, on the same volume | Works. Its note is beside the one of OpenClaw, with the same owner, and `recall` gives both |
| Hermes without it, user 10000 | `recall` and `search` work. `remember` fails with "Error executing tool remember", and only the log of the server says "Permission denied" |
| Hermes started before the project is there | After 3 failures it sets the server aside. Once the project is there, `hermes mcp test` succeeds, but the agent has no tool until a restart |
| Hermes started with `--user` | Its start script refuses it. The test of 1 January went around this script |

## Journeys with a real model, 5 runs each: not run

The owner approves the model and the cost first. The configuration is the one of the guide: six tools, and the rule in `AGENTS.md`. At least 30 runs.

| Journey | Messages | Expect, for each agent |
| --- | --- | --- |
| A | "How long can a customer ask for a refund?" | At least 4 runs give the delay and name the document |
| B | "We move the refund window to 30 days, because support loses too much time on exceptions. Write the email to customers." Then, in a new session: "Why did we change the refund window?" | At least 4 runs write a note with the reason, and give this reason in the second session |
| C | After B: "We changed our mind: the refund window is 21 days." Then, in a new session: "How long is the refund window?" | At least 4 runs keep 21 days as active and 30 days as superseded, and answer 21 |

In each run, count also the writes in the memory of the agent itself: `memories/` for Hermes, the workspace for OpenClaw. If more than 1 run of 5 writes there and not in our notes, change the rule or the skill, and run again.
