# How does an agent find exact names?

Results of `python -m scripts.benchmark_agent_exact_matches --run`, on 2026-12-31. The questions, the expected answers and the scores were written before the runs, and not changed after.

## What was compared?

Claude Code, with the model `claude-sonnet-5-6`, answered ten questions three times in each setting: 90 runs, 5.84 USD. The corpus is the code and the documentation of this repository at the commit `709899d`, 176 files.

| Setting | What the agent has |
| --- | --- |
| Former tools | The MCP tools of the commit `709899d`, without a filter on `text` |
| New tools | The MCP tools with `contains` and `matches` on `text` |
| Files | `Grep`, `Glob` and `Read` on the same files, and no knowledge base |

## What are the results?

An answer is right when it names all the expected items, and no other.

| Questions | Runs | Former tools | New tools | Files |
| --- | --- | --- | --- | --- |
| Files that use a name or a pattern | 15 | 10 | 12 | 12 |
| Variables that follow a pattern | 3 | 0 | 0 | 3 |
| Name that does not exist | 6 | 6 | 6 | 6 |
| Question in plain words | 6 | 6 | 6 | 6 |
| All, right answers | 30 | 22 | 24 | 27 |
| All, answers that miss an item | 30 | 5 | 0 | 0 |
| Mean calls | | 7.3 | 2.3 | 1.9 |
| Mean time | | 24 s | 10 s | 7 s |
| Mean cost | | 0.139 USD | 0.039 USD | 0.017 USD |

## What does it show?

- __With the new tools, no answer misses an item.__ With the former ones, 5 of 30 do. The agent often said that its list could be incomplete, and advised to run `grep`.
- __The new tools cost 3.6 times less than the former ones.__ The agent no longer repeats a search to make its list longer.
- __Plain files remain better for an agent that has them.__ Same completeness, for less than half the cost. The knowledge base is for an agent without a shell or the files, and for documents that `grep` does not read, such as PDF.
- __Questions in plain words cost more than before__: 0.041 USD against 0.024, all in one of the two questions. The agent searched, then read more to check. The answers were right in all settings.

## Why are answers of the new tools counted as wrong?

All 6 have too many items, and none too few.

- Three list two pages that have only `DUCKDB_VECTORS_LOCK_TIMEOUT`, for a question on `lock_timeout`. The agent ignored the case. The three runs with the files did the same.
- Three name `DUCKDB_VECTORS_DATABASE` to say that it is __not__ in the code. The score reads names, not sentences, so this is a limit of the score.

## How far can it be trusted?

One model, one corpus, ten questions, three runs each: enough to see a cost divided by three, not to compare 24 right answers with 27. The questions were written by the authors of the change, most of them about exact names. The documents are text files, the case where `grep` is at its best.

The new tools are those of the commit `c328ea2`. During the last minute of the runs, the description of `assign_labels` changed in the working tree. The servers of the comparison only read, so they do not offer this tool.
