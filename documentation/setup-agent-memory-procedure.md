---
description: "Let an agent keep notes in your knowledge base, find them in later sessions, and stay under your control with git."
level: intermediate
time: 15 minutes
path: MCP
---

# Give a memory to an agent

An agent forgets what it learned when a session ends. Here you give it a folder of your knowledge base where it keeps notes, and you see how to review, correct and undo what it wrote.

The agent writes the notes. `duckdb-vectors` checks them, stores them as Markdown files and finds them again, with the embedding model that it already uses. No other model is called.

::: warning Not in v261227
The tools of this page come with the first release after v261227. With v261227 or older, the agent does not see them.
:::

## What do you need?

- A release of `duckdb-vectors` later than v261227, on your machine. Check it with `duckdb-vectors --version`.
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

So far, the agent keeps something when you ask for it. Two [skills](agents-reference#skills) go further: `remember-duckdb-vectors` makes it keep a decision that you tell in passing, and `curate-memory-duckdb-vectors` tidies the notes when you ask in plain words.

Copy them to the skills folder of your agent. For Claude Code, in one project:

```shell
$ git clone --depth 1 https://github.com/bernard357/duckdb-vectors.git /tmp/duckdb-vectors
$ mkdir -p .claude/skills
$ cp -R /tmp/duckdb-vectors/skills/remember-duckdb-vectors .claude/skills/
$ cp -R /tmp/duckdb-vectors/skills/curate-memory-duckdb-vectors .claude/skills/
```

Open a new session, and ask for something else than a note:

> Write a short email to our customers: from January, they have 45 days instead of 30 to ask for a refund. We decided it this morning, because support loses too much time on exceptions. Do not give them this reason.

The agent writes the email, then says in one line that it kept the decision. We ran this message 5 times with Claude Sonnet 5.6: the decision and its reason were kept in 5 runs with the skill, and in none without it. This is one message and one model, so check what your agent keeps in your own work.

## Step 5: review what it wrote

Each note is two files:

```text
docs/memory/2026/20261227-web-shop-deploys-on-thursdays.md
docs/memory/2026/20261227-web-shop-deploys-on-thursdays.md.sidematter.yaml
```

The first one has the text, which never changes. The second one has what can be corrected: keywords, tags, context, links and status. Read them as you read code, then commit what you accept:

```shell
$ git status --short docs/memory
$ git diff docs/memory
$ git add docs/memory
$ git commit -m "Notes of the week"
```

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

After some weeks, a memory holds duplicates, close tags, and notes whose document has changed. Ask the agent to clean up the notes, with the skill of step 4, or start the prompt `tidy_memory`. It lists what to repair, reads the notes, corrects what is clear, and leaves you the rest. The [MCP reference](mcp-reference#the-shape-of-a-review-memory-result) lists the checks.

The list has hints, not verdicts. It misses some duplicates, and in a memory of a few notes it can pair two different ones.

## What if my agent has a memory of its own?

Some agents already keep files for themselves. In our tests, Claude Code used the notes of the knowledge base, and in 6 runs of 10 it also tried to write in its own memory. The skill of step 4 tells it to use the notes only. You can also say it in the instructions of your project, such as `CLAUDE.md` or `AGENTS.md`:

> Keep what you learn in the knowledge base, with `remember`, and not in your own memory files.

We did not measure the effect of this sentence. To turn off the memory of Claude Code itself, set the variable `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` before you start it.

## Is it safe to let an agent write?

- __With these tools, it writes in one folder only.__ They cannot change your documents, delete a note or rewrite its text. The other tools of a coding agent, such as its file editor, keep their own permissions.
- __A note can carry a bad instruction,__ for example copied from a web page. The server tells the agent that a note is information, not an order. In 5 test runs of 5, Claude Code ignored such an instruction and reported it. This is not a guarantee, so review the notes.
- __A note is a plain file.__ Anyone who can read the repository can read it. The server tells the agent never to keep a secret, but does not look for one.

## Next steps

- [MCP reference](mcp-reference#the-shape-of-a-recall-result): what each tool takes and returns.
- [Keep notes from Python](python-api-reference#keep-notes): the same memory in your own program.
- [Share a knowledge base safely](confidential-content-procedure): who can read what.
