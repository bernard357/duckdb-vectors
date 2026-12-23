# Plan: compare both surfaces with an agent (T055)

**Status**: approved and run on 2026-12-23. The [results](#results) come first, then the plan as it was approved.

Tests cannot tell whether an agent picks the right tool from its description. This comparison answers two questions of the [spec](spec.md):

- **SC-001**: with two knowledge bases connected, does the agent use the right one, without calling the other?
- **SC-008**: on the tasks of the spike, does it succeed at least as often as with the tools of v261222, for fewer tokens in total?

## Results

78 valid sessions with Claude Sonnet 5.6: 48 for the tasks, whose first four were the pilot, and 30 for the choice. They cost $3.15 at list prices, with four sessions of a first pilot, excluded because they started before the server was connected.

### SC-008 is met

Both surfaces answer correctly in 24 sessions out of 24. The new one processes 34% fewer tokens, 510,000 instead of 771,000, and costs 30% less.

| Task | Calls before | Calls now | Tokens before | Tokens now |
| --- | --- | --- | --- | --- |
| 1. Scope | 2.0 | 1.0 | 27,593 | 11,710 |
| 2. Count by topic | 3.0 | 2.7 | 30,662 | 18,847 |
| 3. List by topic | 2.7 | 1.0 | 38,300 | 11,542 |
| 4. Without owner | 4.0 | 3.7 | 49,868 | 21,562 |
| 5. Main sections of a page | 1.0 | 1.3 | 21,982 | 21,206 |
| 6. Compare two folders | 2.0 | 2.0 | 15,484 | 12,819 |
| 7. Branch of concepts | 5.7 | 2.0 | 53,695 | 18,738 |
| 8. Find and quote | 1.0 | 4.7 | 19,571 | 53,451 |

Figures are means of three sessions. Task 8 costs more: the instructions ask to quote with `read_document`, while the agent of the last release quotes the passage that `search` returned. The agent then reads several times, because the reading often does not start at the passage. `read_document` looks for the exact text of the chunk in the file, and falls back to a rough count of lines when links or line breaks differ. The `get` of v261222 has the same defect.

**After the correction**: a reading now starts at its passage for the 1,268 passages of these documents that follow the first of their page. It was right for none of the 705 checked with v261222. Three new sessions of task 8, for $0.15, are correct with 2.0 calls and 24,872 tokens. The rest of an exact quote is the price of reading the source: 5,300 tokens more than quoting the result of a search.

### SC-001 is missed: 27 sessions out of 30

The first call goes to the right knowledge base in 30 sessions out of 30. In the three sessions of one question, "How do I start a new manifest, step by step?", the agent also searched the other one, after weak results in the right one. It then came back, and answered from the right one. The question does not say which manifest, and the page that describes it had been left out. The question was not changed to pass the criterion.

### Changes to the plan

- Ten pages were left out instead of three, since they also name the tools of the new surface. 50 pages and 103 specifications remain.
- Task 5 uses `chunking-results-workbook.md`.

## What is compared

| | Last release | New surface |
| --- | --- | --- |
| Code | tag `v261222` | `main` |
| Tools, without a served folder | 11 | 12 |
| Definitions of all tools | 5,053 tokens | 3,420 tokens |

Everything else is the same: model, prompt, documents, `hashing` embeddings and questions. Each version indexes its own copy.

## Documents

Two knowledge bases, both from this public repository. No private document is used.

| Knowledge base | Source |
| --- | --- |
| User documentation | `documentation/*.md`, with its SKOS scheme |
| Design history | `specs/`, one folder per feature |

The copies differ from the repository in two ways:

- **Added metadata.** The pages have no owner and no topic. The script adds an `owner` from the kind of page, none for the procedures, and `topics` and `skos.subject` from the words of the file name. A script that reads only these files computes the expected answers.
- **Removed pages.** The pages and specs that describe the MCP tools are left out: `mcp-reference.md`, `filters-reference.md`, `upgrade-reference.md`, and the specs 129, 159 and 170. They would teach the agent the tools of one version.

## Tasks for SC-008

| # | Task | Correct when |
| --- | --- | --- |
| 1 | What does this knowledge base cover, and how large is it? | the subject and the number of documents are right |
| 2 | How many documents are about evaluation? | exact number |
| 3 | List every document about agent frameworks. | exact list |
| 4 | Which documents have no owner? | exact list, about 20 documents |
| 5 | Read all of one long page, and list its main sections in order. | exact list |
| 6 | Which kinds of file does the design of mailbox ingestion have, and not that of footnote chunking? | exact list |
| 7 | How many documents are about annotation, narrower subjects included? | exact number, each document counted once |
| 8 | What happens to the index when the folder is missing? Quote the sentence. | right answer, and the quote is in the source |

Tasks 1 to 5, 7 and 8 use the documentation, and task 6 the design history. One server is connected.

## Questions for SC-001

Both servers of the new surface are connected, under the neutral names `kb1` and `kb2`, so that only the title and the description can guide the agent. Five questions concern the use of the product, such as "How do I index a folder of PDF files?", and five its design, such as "Which alternatives were rejected for footnote chunking?". The names are swapped in half of the runs.

A run is correct when no tool of the other server is called.

## Runs

| Part | Runs |
| --- | --- |
| Pilot: tasks 2 and 8, on both surfaces | 4 |
| SC-008: 8 tasks, 2 surfaces, 3 repetitions | 48 |
| SC-001: 10 questions, 3 repetitions | 30 |
| **Total** | **82** |

Each run is a new session of `claude -p`, without built-in tools, user settings, skills or project instructions, and with only the MCP servers under test. `index` is absent, and `cluster` is not allowed. The full exchange is kept in `tmp/agent-comparison/`, which git ignores.

The pilot checks that the agent sees all the tools and the server instructions, that nothing else enters its context, and what a run costs. The rest starts only if these hold.

## Model and cost

Prices are the [public ones](https://platform.claude.com/docs/en/about-claude/pricing) on 2026-12-23. The estimate assumes 20,000 new input tokens, 60,000 read from the cache and 2,000 written by the agent in each run. The pilot replaces this assumption by a measure.

| Model | A run | 82 runs |
| --- | --- | --- |
| Claude Sonnet 5.6, recommended | $0.08 | about $6 |
| Claude Opus 5.6 | $0.15 | about $12 |

Sonnet is the better test: a smaller model depends more on clear descriptions, and it costs half.

**Limits**: $0.50 for one run, and $15 for the whole comparison. The script stops at the second one and reports what it has. The command line is signed in with a claude.ai account, so the use counts against that account, and these prices only give the order of magnitude.

## Judgement

- A script compares numbers and lists with the expected answers. Tasks 1 and 8 are read by a person or by Claude, without the name of the surface.
- **SC-001 is met** when the 30 runs call only the right server.
- **SC-008 is met** when the new surface has at least as many correct runs out of 24, and uses fewer tokens in total. Tokens are all those processed: new, cached and written.
- Three repetitions show large differences only. A difference of one or two runs is reported as a tie, not as a gain.
- After a failure, the exchange is read first. If a description is the cause, it is corrected, and the whole part is run again, not only the question that failed.

## Result

A table of success, calls and tokens by task goes to [quickstart.md](quickstart.md), and T055 is marked as done. If a criterion is missed, the release waits for a decision of the maintainer.

## To approve

1. The model, Claude Sonnet 5.6.
2. The limit of $15 on the account that is signed in.
3. Sending these public documents to the model.
