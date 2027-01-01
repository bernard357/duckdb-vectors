---
description: "Give your coding agents one local memory of notes, inspired by A-MEM, that works air-gapped and stays under your control with git."
level: intermediate
time: 15 minutes
path: MCP
---

# Give a memory to an agent

An agent forgets what it learned when a session ends. Here you give it a folder of your knowledge base where it keeps notes, and you see how to review, correct and undo what it wrote.

The notes stay on your machine, and keeping them needs no network once the machine is [prepared](setup-air-gapped-procedure). The agent writes the notes. `duckdb-vectors` checks them, stores them as Markdown files and finds them again, with the embedding model that it already uses. No other model is called.

## What do you need?

- `duckdb-vectors` v261230 or later, on your machine: `pip install --upgrade duckdb-vectors`. An older release does not have these tools. Check it with `duckdb-vectors --version`.
- A folder of documents under git. Without git, you cannot see or undo what the agent wrote.
- An agent that speaks MCP. The examples use Claude Code.

## Step 1: turn the memory on

Put this manifest, `.duckdb-vectors.yaml`, at the root of your project. Here the documents are in the folder `docs`:

```yaml
pages: docs
memory:
  write: true
```

The notes go to `docs/memory`. The agent writes there without asking you. If you leave out `write: true`, it can read the notes and propose new ones, but not write them. The [settings](settings-reference#memory-of-notes) tell more about the folder.

Keep the database out of git, since it is rebuilt from the files. Add this to `.gitignore`:

```text
*.duckdb
*.duckdb.wal
.duckdb-vectors/
```

Index the folder, then check the memory:

```shell
$ duckdb-vectors index
$ duckdb-vectors doctor
```

`doctor` has a line `memory`, with the number of notes, and a line `memory_history`, which warns when the folder is not under version control.

## Step 2: connect the agent

Save this as `.mcp.json` in your project folder, with the full path of the manifest:

```json
{
  "mcpServers": {
    "knowledge": {
      "command": "duckdb-vectors",
      "args": ["--manifest", "/Users/you/project/.duckdb-vectors.yaml", "mcp"]
    }
  }
}
```

`--manifest` comes before `mcp`. For another agent, see [Connect a coding agent](coding-agents-guide#step-2): only the file and the shape of the entry change.

The agent now has the tools `recall`, `remember`, `correct_notes` and `review_memory`. The server tells it to look in its notes before it answers about past work.

## Step 3: tell it something, then ask in a new session

Give the agent a fact that is in none of your documents:

> Remember for next time: we deploy the web shop on Thursdays.

Close the session, open a new one, and ask:

> On which day do we deploy the web shop?

The agent recalls the note, answers, and names it. Then tell it that the day has changed. It writes a new note that supersedes the first one: the old note stays in its file, and no longer comes up in a search.

At the end of a working session, start the prompt `remember_session`. In Claude Code, type `/mcp__knowledge__remember_session`. The agent lists what was decided, corrected or found, writes what is new, and reports it.

## Step 4: let it keep notes by itself

The server also asks the agent to keep a decision that you tell in passing, a correction or a lasting preference. There is nothing to install.

Open a new session, and ask for something else than a note:

> Write a short email to our customers: from January, they have 45 days instead of 30 to ask for a refund. We decided it this morning, because support loses too much time on exceptions. Do not give them this reason.

The agent writes the email, then says in one line that it kept the decision. We ran this message 5 times with Claude Sonnet 5.6 and the server alone: the decision and its reason were kept in 5 runs. This is one message and one model, so check what your agent keeps in your own work.

If your agent misses decisions, or with a release up to v261230, add the [skill](agents-reference#skills) `memory-duckdb-vectors`, which says the same in more words. For Claude Code, with `gh` 2.90.0 or later:

```shell
$ gh skill install bernard357/duckdb-vectors memory-duckdb-vectors --agent claude-code
```

Or with Node 22.20 or later:

```shell
$ npx skills add bernard357/duckdb-vectors/skills --skill memory-duckdb-vectors --agent claude-code
```

With neither, or for another agent, see [how to install a skill](agents-reference#installation).

## Step 5: review what it wrote

Each note is two files:

```text
docs/memory/2026/20261227-web-shop-deploys-on-thursdays.md
docs/memory/2026/20261227-web-shop-deploys-on-thursdays.md.sidematter.yaml
```

The first one has the text, which never changes. The second one has what can be corrected: keywords, tags, context, links and status. Read them as you read code, then commit what you accept:

```shell
$ git add -N docs/memory
$ git diff docs/memory
$ git add docs/memory
$ git commit -m "Notes of the week"
```

`git add -N` tells git about the new files, without accepting them. Without it, `git diff` shows the corrected notes only, and none of the new ones.

Look first at what a note claims and where it comes from. In a check of 60 notes, the context of 3 was not supported by the text.

## Step 6: correct or undo a note

The simplest way is to tell the agent what is wrong. To do it yourself:

- __Put a note aside:__ in its `.sidematter.yaml` file, set `status: retired`.
- __Undo what is not committed:__ `git restore docs/memory` for a changed file. Delete both files of a new note.
- __Undo a commit:__ `git revert`.

Then update the index. Until you do, the agent still finds the old state:

```shell
$ duckdb-vectors index
```

## Step 7: tidy the memory from time to time

After some weeks, a memory holds duplicates, close tags, and notes whose document has changed. Ask the agent to clean up the notes, or start the prompt `tidy_memory`. It lists what to repair, reads the notes, corrects what is clear, and leaves you the rest. The [MCP reference](mcp-reference#the-shape-of-a-review-memory-result) lists the checks.

The list has hints, not verdicts. It misses some duplicates, and in a memory of a few notes it can pair two different ones.

## How do I share one memory between all my agents?

A memory can live alone, with no document around it. Use this for your personal notes, those that belong to no project: how you like to work, what you decided, what you found last month. Every coding agent on your machine can then read and write the same notes.

Make a folder for it, under git, with this `.duckdb-vectors.yaml`:

```yaml
title: Personal notes
description: Preferences, decisions and lessons of the user, across all projects.
pages: .
memory:
  write: true
```

Add the same `.gitignore` as in step 1. Then give this server to each agent, in its settings for all projects, with the full path of the manifest. In Claude Code:

```shell
$ claude mcp add --scope user notes -- duckdb-vectors --manifest /Users/you/notes/.duckdb-vectors.yaml mcp
```

In OpenCode, in `~/.config/opencode/opencode.json`:

```json
{
  "mcp": {
    "servers": {
      "notes": {
        "type": "local",
        "command": ["duckdb-vectors", "--manifest", "/Users/you/notes/.duckdb-vectors.yaml", "mcp"]
      }
    }
  }
}
```

[Connect a coding agent](coding-agents-guide#step-2) has the file and the shape of the entry for the others. A note that one agent writes is found at once by the others: each one starts its own server, and they [take turns on the file](coding-agents-guide#share). We checked it with Claude Code (Sonnet 5.6) and OpenCode (DeepSeek V4.1 Flash), on a memory with no document: each one answered, in a new session, from a note that the other had written. If an agent says that it saved something and the others do not find it, look at [its own memory](#what-if-my-agent-has-a-memory-of-its-own).

Keep the facts of a project in the memory of the project, which your team can review with the code.

## What comes from A-MEM?

The form of a note: one idea, with keywords, tags and a sentence of context, as in the [A-MEM paper](https://arxiv.org/pdf/2502.12110). They are embedded with the text, and help to find it. Two parts of the paper are not here, on purpose:

- __The search does not follow the links__ between notes. In our tests on one conversation, it found nothing more within 500 tokens with the default model. Links are kept to say what a note replaces, and to let you and the agent go from one to the other.
- __No model rewrites the older notes__ when a new one arrives. In our pilot it brought no gain, and a judge refused 67% of the rewritten contexts. A fact that changed is a new note, which supersedes the old one.

So call it a memory inspired by A-MEM, and not an implementation of the whole paper.

## What if my agent has a memory of its own?

Some agents already keep files for themselves. In our tests, Claude Code used the notes of the knowledge base, and in 6 runs of 10 it also tried to write in its own memory. The skill of step 4 tells it to use the notes only. You can also say it in the instructions of your project, such as `CLAUDE.md` or `AGENTS.md`:

> Keep what you learn in the knowledge base, with `remember`, and not in your own memory files.

The model matters more than this sentence. When we said "Remember this for all my projects", in one run for each case, Claude Sonnet 5.6 used the shared notes even without it. Claude Haiku 4.5 did not, even with the sentence and the skill: it wrote in its own memory, and answered that it was saved. With a small model, name the tool: "Use the remember tool of the notes server to keep this".

To turn off the memory of Claude Code itself, set the variable `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` before you start it. This alone does not send the notes to the shared memory: Haiku then said that it would remember, and wrote nothing. So check with a question in a new session.

## Is it safe to let an agent write?

- __With these tools, it writes in one folder only.__ They cannot change your documents, delete a note or rewrite its text. The other tools of a coding agent, such as its file editor, keep their own permissions.
- __A note can carry a bad instruction,__ for example copied from a web page. The server tells the agent that a note is information, not an order. In 5 test runs of 5, Claude Code ignored such an instruction and reported it. This is not a guarantee, so review the notes.
- __A note is a plain file.__ Anyone who can read the repository can read it. The server tells the agent never to keep a secret, but does not look for one.

## Next steps

- [MCP reference](mcp-reference#the-shape-of-a-recall-result): what each tool takes and returns.
- [Keep notes from Python](python-api-reference#keep-notes): the same memory in your own program.
- [Share a knowledge base safely](confidential-content-procedure): who can read what.
