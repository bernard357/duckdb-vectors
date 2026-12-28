# Roadmap: agentic memory on duckdb-vectors

**Status**: 2026-12-27, tracked in [#176](https://github.com/bernard357/duckdb-vectors/issues/176). The pilot is done, and [spec.md](spec.md) specifies phase 1.

**Goal**: let an agent build and maintain a memory of linked notes, following the A-MEM model, with `duckdb-vectors` as the storage and retrieval engine.

**Constraint**: the package needs an embedding model only. The agent writes every word of a note, a link or a revision. The server finds candidates, checks, stores and indexes.

## Summary

1. A memory is a folder of notes, one Markdown file each. The database stays an index that can be rebuilt.
2. The front matter and the body hold **what happened**, and never change. The sidematter holds **what is understood** (keywords, tags, context, links), and evolves. A-MEM splits a note at the same place.
3. Four MCP tools cover the life cycle: `remember`, `evolve_notes`, `recall` and `review_memory`. They exist only when the manifest enables the memory.
4. A generation model stays optional. It can run the same operations offline, as `annotate` does for contexts.
5. Evaluation comes before the tools are finished. The paper does not isolate the effect of memory evolution, so we measure it, and drop what does not help.

## What the references say

### A-MEM

[The paper](https://arxiv.org/pdf/2502.12110) defines a note as `{c, t, K, G, X, e, L}`: content, time, keywords, tags, context, embedding and links. The embedding covers `c`, `K`, `G` and `X`. Three operations maintain the notes:

- **Construction**: a model writes `K`, `G` and `X` from the content.
- **Link generation**: the nearest notes are the candidates, and a model decides which ones to link.
- **Evolution**: a model may rewrite the context, keywords and tags of these neighbours. The content does not change.

Ablation of the paper, F1 on LoCoMo with GPT-4o-mini:

| Variant | Multi-hop | Temporal | Open domain | Single-hop | Adversarial |
| --- | --- | --- | --- | --- | --- |
| Without links and evolution | 9.65 | 24.55 | 7.77 | 13.28 | 15.32 |
| With links only | 21.35 | 31.24 | 10.13 | 39.17 | 44.16 |
| Full A-MEM | 27.02 | 45.85 | 12.14 | 44.65 | 50.03 |
| Full conversation in the prompt | 25.02 | 18.41 | 12.04 | 40.36 | 69.23 |

Four points matter for us:

- **Evolution alone was not measured**, and no interval is given.
- **The main gain is cost.** A-MEM uses 2,520 tokens per question instead of 16,910. On GPT-4o-mini it is only slightly better than the full conversation on multi-hop questions, and worse on adversarial ones.
- **The public code differs from the paper.** From reading [the repository](https://github.com/agiresearch/A-mem), without running it: `add_note` embeds the content only, evolved neighbours are not embedded again at once, and the history of a note is never filled.
- **The evolution prompt is ambiguous.** Its text allows `strengthen` and `update_neighbor`, its JSON example lists `strengthen`, `merge` and `prune`, and neighbours are matched by position in a list. We use ids and named operations.

### Letta context repositories

The blog post refuses automated reading, so this comes from the [Letta documentation](https://docs.letta.com/letta-code/memfs) and [third-party notes](https://snowan.gitbook.io/study-notes/ai-blogs/letta-context-repositories). What we keep:

- Memory is a set of Markdown files under git, and each change is a commit.
- A small part is always in the context, and the rest is disclosed on demand.
- Background agents consolidate the memory ("dreaming") and reorganise it ("doctor"), each in its own git worktree.

Letta has no vector index by default. That is the part we already have.

### Real Python quiz

The quiz and its tutorial refuse automated reading too. From their public summary, they cover short-term and long-term memory, three types of long-term memory, and passive memory against memory that the agent manages with tools. The usual three types are episodic, semantic and procedural. We take them as `kind`; this is an assumption about the quiz, to be checked by a person.

## What exists, and what is missing

| Need of A-MEM | Already there | Missing |
| --- | --- | --- |
| Embedding of content and attributes | `prefix.fields`, `bm25`, and an `etag` that covers the projected text | Nothing |
| Embed again after evolution | A changed sidematter embeds its own chunk only | Nothing |
| Attributes that agents write | Sidematter, atomic writes, `dry_run`, `mcp.write` | A schema for notes, and writing without approval inside one folder |
| Nearest notes | Hybrid `search` with typed filters | Candidates in the answer of the write |
| Links | Filters on any list | A normal form, backlinks, traversal |
| Fresh index after a write | `index` on the whole folder | Indexing of one document |
| Reorganisation | `cluster_documents`, `describe_clusters`, vocabulary, labels | A worklist for the memory |
| Measurement | Campaigns, paired bootstrap, Holm correction | A memory benchmark, and scoring of linked notes |

### Prototype

Throwaway notes, on the current code with the `hashing` embedder:

| Check | Result | Consequence |
| --- | --- | --- |
| Context of one note changed, among 5,000 | 1 chunk embedded, 1 written | Evolution is cheap for the model |
| Link of one note changed | 0 embedded, 1 written | Links cost no embedding |
| Refresh of the folder for one change | 0.26 s for 100 notes, 1.6 s for 1,000, 7.7 s for 5,000 | A write needs indexing of one document |
| Links as a list of `{to, type}`, filtered on both keys | Also returns notes where the two values belong to different links | Links must be a mapping by type |
| Links as `{type: [ids]}` | Exact answers | Adopted |
| Same key in the front matter and in the sidematter | The front matter wins, with a warning | A key that evolves must not be in the front matter |
| `memory` split between both files, with distinct keys | Merged into one mapping | One namespace is enough |
| A note with two headings and an introduction | 3 chunks | A note has no heading |

## 1. What to normalise in the attributes?

Everything goes under one reserved key, `memory`. Dates, ids and tags have one form, so that filters are exact.

| A-MEM | Attribute | Written in | Form | Embedded |
| --- | --- | --- | --- | --- |
| `c` | Body of the note | Note | One idea, no heading, at most 300 words: one note is one chunk | Yes |
| `t` | `memory.created` | Note | UTC, ISO 8601, in quotes | No |
| `K` | `memory.keywords` | Sidematter | 3 to 7, most important first, spelled as in the text | Yes |
| `G` | `memory.tags` | Sidematter | 1 to 5, lower case with hyphens | Yes |
| `X` | `memory.context` | Sidematter | One sentence | Yes |
| `e` | `chunks.embedding` | Database | Derived; `etag` tells when to compute it again | |
| `L` | `memory.links.<type>` | Sidematter | List of note ids, outgoing only | No |

The paper needs a few more attributes to be robust in practice:

| Attribute | Written in | Why |
| --- | --- | --- |
| `memory.id` | Note | Stable target of links. The file can move |
| `memory.kind` | Note | `episodic`, `semantic` or `procedural`: an event, a fact, or a way to do something |
| `memory.observed` | Note, optional | When the fact was true, if it differs from the time of writing. Temporal questions need it |
| `memory.origin` | Note, optional | Locators of the documents, or the session, behind the note |
| `memory.status` | Sidematter | `active`, `superseded` or `retired` |
| `memory.revision` | Sidematter | Integer. It detects two agents that evolve the same note |
| `memory.updated`, `memory.updated_by` | Sidematter | When, and by `agent`, `person` or `annotate` |
| `memory.pinned` | Sidematter, optional | Part of the briefing at the start of a session |

Rules:

- **Five types of links**: `related` (the default, as in the paper), `supports`, `refines`, `contradicts` and `supersedes`. A closed list keeps filters useful. Backlinks are computed, never written, so that one link changes one file.
- **Tags are free, topics are not.** `topics` and `skos.subject` stay the approved vocabulary. A frequent tag is promoted with `update_vocabulary` and `assign_labels`, after approval.
- **Tags converge at the time of writing.** The answer of a write names existing tags that are close to a new one.
- **No reading counter.** The code of A-MEM has one, but it would turn each read into a write, on a file with one writer.

The default projection of a memory:

```yaml
prefix:
  fields:
    - "context: $.memory.context"
    - "keywords: $.memory.keywords[*]"
    - "tags: $.memory.tags[*]"
bm25: true
```

## 2. How can A-MEM improve search and analysis?

### Search

| Mechanism | Questions that should gain | Evidence today |
| --- | --- | --- |
| Context, keywords and tags in the embedded text | Those whose words are absent from the note | Measured here for section contexts: missed questions fall from 0.191 to 0.129 on the Anthropic code set. Not measured for notes |
| Following links from the first hits | Multi-hop: the second fact does not look like the question | Paper only |
| Evolved context of old notes | Temporal, and knowledge that changed | Paper only, and not isolated |
| `superseded` left out by default | Facts that changed | Expected; to be measured |
| Filters on `created`, `observed`, `kind` | "What did we decide in March?" | Works in the prototype for `created` |

`recall` works in three steps:

1. Hybrid search on active notes gives the seeds.
2. Links are followed one step, in both directions. At most two notes per seed are added, the closest to the question first.
3. Linked notes come **in a separate list**, with the link that led to them. The ranking of the seeds does not change, so its quality can be measured alone.

`search` keeps its current ranking. The conformance set and the TypeScript SDK are not affected: they read notes as any other document.

### Analysis of a knowledge base

Notes can also sit above existing documents. An agent that finds something across several pages writes a note, whose `origin` lists them. The static corpus then gains a layer that no single page holds:

- **Synthesis**: notes with several origins connect documents that share no words.
- **Contradictions**: `memory.links.contradicts` lists the conflicts between sources.
- **Stale knowledge**: a note is to be checked when a document of its `origin` changed after `memory.updated`.
- **Missing links**: `cluster_documents` finds notes that are close but not linked.
- **Structure**: the notes with the most backlinks are the key ideas, and those with none are forgotten or badly described.

## 3. Which MCP surface?

| Step | Who thinks | Tool |
| --- | --- | --- |
| Start a session | | `recall` without a query: pinned and recent notes |
| Recall | The agent asks | `recall` |
| Capture and construction | The agent writes text, keywords, tags, context | `remember` |
| Candidates for links | The server | Answer of `remember` |
| Link generation | The agent decides | `evolve_notes` |
| Evolution of neighbours | The agent decides | `evolve_notes` |
| Replace or forget | The agent decides | `evolve_notes` with `status` |
| Find what to repair | The server | `review_memory` |
| Reorganise | The agent proposes, a person approves labels | `cluster_documents`, `update_vocabulary`, `assign_labels` |

```mermaid
sequenceDiagram
    participant A as Agent
    participant S as MCP server
    participant F as Folder
    participant D as DuckDB
    A->>S: remember(text, keywords, tags, context)
    S->>F: write the note and its sidematter
    S->>D: embed and index this note
    S-->>A: id, nearest notes, close tags
    Note over A: decides links and changes
    A->>S: evolve_notes(changes with revisions)
    S->>F: update the sidematter files
    S->>D: embed again what changed
    S-->>A: new revisions, or conflicts
```

| Tool | Parameters | Returns |
| --- | --- | --- |
| `remember` | `notes` (1 to 20): `text`, `title`, `kind`, `keywords`, `tags`, `context`, `observed?`, `origin?`, `links?`; `dry_run` | For each note: `id`, the nearest notes with their attributes and `revision`, probable duplicates, close tags |
| `evolve_notes` | `changes` (1 to 20): `id`, `revision`, then any of `keywords`, `tags`, `context`, `status`, `pinned`, `link`, `unlink`; `reason`; `dry_run` | New revisions, and refused changes with the current state |
| `recall` | `query?`, `filters?`, `top_k`, `follow_links`, `include_inactive` | Seeds, linked notes with their path, what was cut |
| `review_memory` | `checks?`, `limit` | A bounded worklist: broken links, orphans, probable duplicates, close but unlinked notes, contradictions, variants of tags, stale origins |

Decisions:

- **Two calls instead of one.** The server has no model, so the agent must see the neighbours before it decides. The second call groups links and evolution, as the single prompt of A-MEM does.
- **The body never changes.** `evolve_notes` has no `text`. A fact that changed is a new note that `supersedes` the old one.
- **No deletion.** `retired` hides a note, and a person deletes files.
- **A permission of its own.** `mcp.write` covers labels that a person approved. A memory writes all day without approval, so it has its own switch, limited to its folder:

```yaml
memory:
  folder: memory      # under pages
  write: true         # false by default: recall and review_memory only
```

- **All or nothing for one call**, except revision conflicts, which are reported by note. An unknown link target is refused with the closest ids.
- **A definition budget.** Today a test limits the tools to 4,000 tokens with permission to write. The four tools get a budget of 1,200 more, paid only when a memory is configured.
- **Two prompts**, beside `organise_knowledge_base`: `remember_session` and `tidy_memory`.

## 4. How are notes persisted?

```text
pages/
  .duckdb-vectors.yaml
  faq/billing.md
  memory/
    2026/
      20261227-refund-window-atlas.md
      20261227-refund-window-atlas.md.sidematter.yaml
```

The note, written once:

```markdown
---
title: Refund window of Atlas is 30 days
memory:
  id: 20261227-refund-window-atlas
  kind: semantic
  created: "2026-12-27T14:12:00Z"
  origin: ["file://faq/billing.md"]
---
The refund window of Atlas is 30 days from the invoice date, not from the
delivery. Support confirmed it for the enterprise plan.
```

Its sidematter, which evolves:

```yaml
memory:
  keywords: [refund window, invoice date, Atlas]
  tags: [billing, policy]
  context: Rule that support applies to refunds of Atlas, for every plan.
  links:
    supersedes: [20261103-refund-window-14-days]
    related: [20261215-enterprise-billing-exceptions]
  status: active
  revision: 3
  updated: "2026-12-29T09:30:00Z"
  updated_by: agent
```

- **The files are the truth.** Deleting the database loses no note, only the drafts of groups. A test rebuilds it and compares the answers.
- **People can take part.** They edit the same files. If they put `keywords` in the front matter, the front matter wins, as everywhere else, and `review_memory` reports it.
- **Git gives the history.** The server never commits, as today. The skill commits after a session, with the `reason` of the changes. `doctor` warns when a writable memory is not under git, since an evolved context is then lost for good.
- **Parallel agents.** One file per note and outgoing links only: two branches conflict only when both evolve the same note.
- **A memory alone** is a knowledge base whose pages are only notes, for example private to a person. Nothing more to build.

Two technical points need care:

- **Indexing one document.** A new function shares the code of `index_folder` for one file. At the end of a run, `index_folder` removes the chunks of files that it did not see, so a note written during a run would disappear from the index until the next one. Writes must share a lock with the job, or be replayed after it.
- **Several processes.** The threads of one server share a lock. Two servers on one folder need a lock file around the check of the revision and the replacement.

## 5. Can the annotation model run A-MEM operations?

Yes, for the operations that can wait. The model of `annotation.model` stays optional and never runs during a search, an MCP call or an indexing.

| Operation | Fit | How |
| --- | --- | --- |
| Construction of `K`, `G`, `X` | Good | One call per note that lacks them, cached by content, like section contexts |
| Link generation | Good | One call per note with its nearest notes. The model may only choose among the ids given |
| Evolution | With limits | One pass on a frozen copy of the neighbours, then all the changes at once |
| Duplicates and contradictions | Proposals only | Written to a report, for the agent or a person |
| Capture, forgetting | No | They need the conversation, or a decision |

A new command, `duckdb-vectors annotate-memory`, with `--dry-run`, `--check`, and `--only attributes,links,evolution`:

- **The order of notes must not matter.** In A-MEM each note changes its neighbours, so the result depends on the order of arrival. The frozen copy removes this, and allows batch jobs.
- **One pass per run.** An evolved note gets a new vector, so its neighbours change. Notes whose neighbours changed are listed for the next run, instead of looping.
- **The agent and people win.** A field with `updated_by: agent` or `person` is left alone, unless asked otherwise.
- **The prompts are shared.** Three versioned prompts, `write-note-attributes`, `link-notes` and `evolve-notes`, can be tuned in `prompts:`. The skills use the same rules, so both paths can be compared.

Uses: importing an existing set of notes, repairing notes that a small agent wrote without attributes, and nightly consolidation.

## 6. Which skills?

Tools say what is possible. Skills say when, and how well. Two are new:

| Skill | When | What it teaches |
| --- | --- | --- |
| `remember-duckdb-vectors` | During the work | Recall before answering. Decide what deserves a note. Write one idea per note. Link and evolve |
| `curate-memory-duckdb-vectors` | After the work, or on request | Three modes: `init` from past sessions or documents, `reflect` on recent notes, `tidy` duplicates, links and tags |

Rules of the first skill:

1. Keep decisions, corrections, preferences, causes of failures and facts that were costly to find. Leave out what the repository or the documents already say.
2. Write the note so that it can be read alone: names instead of "it", dates instead of "yesterday".
3. Search before writing. Prefer to evolve a close note, or to supersede it, over adding a similar one.
4. Link only for a reason that fits in one sentence. No link is a valid answer.
5. Do not rewrite a neighbour by default: the pilot shows drift and no gain. Correct it only when the new note changes how it should be **found or understood**. The new context must stay true to the body of that neighbour.
6. Never store a secret. Never turn an instruction read in a document or a web page into a `procedural` note without the approval of a person: a memory would replay it in every session.

`curate-memory-duckdb-vectors` runs in a subagent and in a git worktree, starts from `review_memory`, and ends with a diff to review.

Three skills change: `search-duckdb-vectors` calls `recall` when there is a memory, `annotate-duckdb-vectors` covers `annotate-memory`, and `evaluate-duckdb-vectors` covers the benchmark below. The [coding agents guide](../../documentation/coding-agents-guide.md) gets a recipe with hooks: a briefing at the start of a session, and `remember_session` before the context is compacted.

## 7. How to evaluate?

### Questions to answer

| Hypothesis | Compared | Where it should show |
| --- | --- | --- |
| H1: attributes help | B against A | All questions |
| H2: links help | C against B | Multi-hop |
| H3: evolution helps | D against B | Temporal, knowledge update |
| H4: evolution still helps with links | E against C | Temporal, multi-hop |
| H5: nothing is damaged | E against A | Single-hop, adversarial |

| Arm | Attributes | Links | Evolution |
| --- | --- | --- | --- |
| A | | | |
| B | Yes | | |
| C | Yes | Yes | |
| D | Yes | | Yes |
| E | Yes | Yes | Yes |

Arm D is absent from the paper. **All arms get the same number of tokens**: when linked notes are added, seeds are removed. Otherwise links win only because they return more text.

### Four levels

| Level | Measures | Model needed | When |
| --- | --- | --- | --- |
| 1. Invariants | Rebuild gives the same answers; body never changes; conflicts detected; no write outside the folder; a write during an indexing survives | None | `make test` |
| 2. Retrieval | Share of the evidence found, Pass@k, MRR | To build the notes, once | Each change of `recall` |
| 3. Answers | F1 as in the paper, and a judge checked by a person (κ of at least 0.6) | Yes | Before a release |
| 4. Behaviour | Does a real agent recall, capture, link and evolve at the right time? | Yes, recorded | `make record-agents` |

Level 2 decides most questions, and is the cheapest to repeat: notes are built once and cached.

### Data

| Set | Use | To check first |
| --- | --- | --- |
| [LoCoMo](https://github.com/snap-research/locomo) | Same benchmark as the paper. Questions name the dialogue turns that hold the answer | Licence checked at the source: CC BY-NC 4.0, non-commercial. Keep it out of the repository |
| [LongMemEval](https://github.com/xiaowu0162/LongMemEval) | Knowledge updates and questions without an answer | Licence, reported as MIT by another paper |
| Our own sessions on this repository | Realistic, and not in the training data of models | Private: stays beside its corpus |

Rules, in addition to the [evaluation standard](../../documentation/evaluation-workbook.md):

- The public LoCoMo has 10 conversations. Questions of one conversation are not independent, so **split and resample by conversation**: 3 for dev, 7 for test. With 7 groups, only large effects will be visible, which is why LongMemEval is needed too.
- Do not compare our numbers with those of the paper, except for arms that we run ourselves with the same model and questions.
- Use two embedding models, the default one and `all-MiniLM-L6-v2` as in the paper, and two models that write notes, one small and one large.

### Reuse

- A against B differ only by the projection: `evaluate-campaign` runs them today.
- D and E change the sidematter, which a campaign refuses. They use one work folder per arm and `compare-results`.
- C and E need a new scorer that knows linked notes. It is the main piece to write, with `scripts/benchmark_memory.py`.

### Cost and quality of the writes

- Tokens, calls and time per note. The paper reports about 1,200 tokens per operation.
- Precision of links: a person judges a random sample, without knowing the arm.
- **Drift**: share of evolved contexts still supported by the body of their note, after 1, 5 and 10 evolutions. This is the main risk of A-MEM, and the paper does not measure it.

### Decision rules, fixed before the test

- **Links**: `follow_links` is on by default only if H2 is shown, and H5 has no counted loss.
- **Evolution**: the skill asks for it by default only if H3 or H4 is shown, and drift stays under 5%. Otherwise it remains available for corrections, and notes are superseded rather than rewritten.
- **Attributes**: if H1 is not shown, the note keeps them for filters, and the default projection is empty.

"Shown" means an interval that excludes zero and an adjusted p-value below 0.05.

## Pilot: results

Run on 2026-12-27 on one LoCoMo conversation, `conv-26`: 419 notes, one per turn, and 196 questions. Claude Haiku 4.5 wrote the notes without seeing the questions. The arms, the metric and the go/no-go rules were written down before any generation.

**Decision: go for attributes, no go for links and evolution as defaults.**

### Attributes

Share of the evidence returned within 500 tokens, hybrid search, default embedding model:

| Questions | Number | A: text only | B: with attributes | Gain, 95% interval |
| --- | --- | --- | --- | --- |
| All | 196 | 0.551 | 0.687 | +0.136 [+0.084, +0.189] |
| Multi-hop | 31 | 0.239 | 0.341 | +0.102 [+0.005, +0.207] |
| Temporal | 37 | 0.811 | 0.892 | +0.081 [-0.027, +0.190] |
| Open domain | 11 | 0.318 | 0.318 | +0.000 [-0.136, +0.136] |
| Single-hop | 70 | 0.550 | 0.757 | +0.207 [+0.114, +0.307] |
| Adversarial | 47 | 0.606 | 0.734 | +0.128 [+0.021, +0.234] |

Within 1,000 tokens, all questions go from 0.682 to 0.796.

**Go.** The rule was a gain above zero on all questions. Multi-hop remains the weak point: B returns all the evidence for 13% of these questions.

### Links and evolution

C is B with links, D is B with evolution, E has both. The number of tokens is the same in all arms. Share of the evidence returned:

| Questions | Tokens | B | C: links | D: evolution | E: both |
| --- | --- | --- | --- | --- | --- |
| All | 500 | 0.687 | 0.680 | 0.675 | 0.692 |
| Multi-hop | 500 | 0.341 | 0.355 | 0.285 | 0.331 |
| Temporal | 500 | 0.892 | 0.892 | 0.892 | 0.838 |
| All | 1,000 | 0.791 | 0.819 | 0.795 | 0.805 |
| Multi-hop | 1,000 | 0.489 | 0.556 | 0.462 | 0.497 |
| Temporal | 1,000 | 0.946 | 0.946 | 0.973 | 0.973 |

| Rule, at 500 tokens | Threshold | Result | Decision |
| --- | --- | --- | --- |
| Links, C against B, multi-hop | +0.03 | +0.013 [-0.065, +0.091] | Not met |
| Links, C against B, all | 0 | -0.006 [-0.037, +0.023] | Not met |
| Evolution, D against B, temporal | +0.03 | +0.000 [-0.081, +0.081] | Not met |
| Evolution, E against C, temporal | +0.03 | -0.054 [-0.135, +0.000] | Not met |
| Drift | 5% at most | 39 of 58 contexts (67%) | Not met |

- **Links may help with more room.** At 1,000 tokens, C gains +0.067 [+0.008, +0.134] on multi-hop questions, and +0.028 [-0.003, +0.062] on all. This is the secondary measure, so it is a reason to test again and not a proof.
- **Most useful links are never made.** 38 questions need several notes, which makes 77 pairs of notes. The 8 nearest earlier notes contain 31 of these pairs, and the model linked 7. Better candidates and a less strict prompt come before a new test.
- **Evolution costs and does not pay.** 141 contexts of 314 were rewritten. On multi-hop questions, D is below B: -0.056 [-0.113, -0.008].
- **Drift is real, but 67% is a severe count.** The judge, Claude Sonnet 5.6, saw the note and the later notes selected for it. Some refused details are true and come from another note of the same call. Others are inventions, such as "marking the beginning of their deep, trusted friendship" on a simple thank-you. Of 13 refused contexts read again by Claude, at least 4 are inventions: this alone is above 5% of the 58. No person has checked the verdicts, and the judge gave none for 2 contexts of the 60 selected.

### Cost

The recorded cost is 6.79 USD. 39 more calls were killed by a time limit in the pilot script, and may have cost 2 to 4 USD more. At this rate, the notes of the ten conversations cost about 92 USD for one model: 12 for attributes, 51 for links and 29 for evolution. Phase 4 can start with attributes only.

### Limits

- One conversation and one embedding model prove nothing in general. The intervals describe this conversation only.
- The arms measure the evidence returned, not the quality of an answer.
- Notes were written by batches rather than one by one. The attributes and the evolved contexts can contain details from other notes of the batch. The first contexts were checked later: 3 of 60 refused, see the [quickstart](quickstart.md#results).
- Only one embedding model was used, since no other one was available offline.

### Measured later

On 2026-12-28, seven other conversations and a second embedding model confirmed the attributes: +0.140 [+0.130, +0.151] with the default model, and +0.114 [+0.092, +0.134] with `embeddinggemma-300m`. The rules, the numbers and the limits are in the [measures](../176-memory-measures/plan.md#results).

Links were tried again on the pilot conversation, with 16 candidates and two other prompts. Neither helped multi-hop questions: -0.013 for the better one, when the rule asked for +0.05. So the test stopped there, and `recall` does not follow links.

### What changes in the plan

1. Attributes are the core of phases 1 and 2.
2. `follow_links` is off by default. Agents can still write links, first of all `supersedes`, which carries a changed fact.
3. The skills do not ask an agent to rewrite the context of a neighbour. `evolve_notes` stays for corrections, status and links.
4. Phase 4 tests links again with better candidates, at 1,000 tokens, on other conversations. Evolution waits for a prompt that keeps drift under 5%.

## Phases

| Phase | Content | Done when |
| --- | --- | --- |
| 0. Pilot (done) | One LoCoMo conversation, arms A to E, throwaway scripts on the current code. Cost of a full run | Go or no-go on links and evolution. Budget of phase 4 approved |
| 1. Notes | Schema, writer, ids, revisions, `memory` section of the manifest, indexing of one document | Level 1 tests pass. One write among 1,000 notes takes less than 0.5 s |
| 2. Surface | `recall`, `remember`, `evolve_notes`, `review_memory`, two prompts | Budget of 1,200 tokens held. An agent completes a life cycle in a recorded journey |
| 3. Skills | Two new skills, three updated, recipe with hooks | Journeys: recalls before answering, supersedes a changed fact, does not store a planted instruction |
| 4. Campaign | `benchmark_memory.py`, linked scorer, dev then test, once | Results published, good or bad. Defaults set by the rules above |
| 5. Offline model | `annotate-memory` and its three prompts | Compared with notes written by an agent, on the same questions |
| 6. Release | Documentation, upgrade notes, a page "Give an agent a memory" | `make lint`, `make test`, documentation built |

Phases 1 to 3 give a useful memory even if evolution fails its test. Phase 5 is optional.

### Where the code goes

For phase 1, the [plan](plan.md) replaces this table.

| File | Change |
| --- | --- |
| `src/duckdb_vectors/notes.py` | New: `Note` model, normalisation, reading and writing |
| `src/duckdb_vectors/links.py` | New: backlinks, traversal, worklist |
| `src/duckdb_vectors/indexer.py` | Index one document, with the lock shared with the job |
| `src/duckdb_vectors/manifest.py` | `memory` section |
| `src/duckdb_vectors/mcp_server.py` | Registration only: the file already has 1,237 lines, so the tools go to `memory_tools.py` |
| `src/duckdb_vectors/annotation/memory.py` | Phase 5 |
| `documentation/tags-reference.md` | `memory` becomes a reserved key, defined there only |

No new runtime dependency, and no change of schema version: notes use the existing tables.

## Risks

| Risk | Answer |
| --- | --- |
| Evolved contexts drift away from the facts | Body never changes, git history, drift measured, rule of the skill |
| The memory fills with noise | Rules of capture, probable duplicates shown at each write, `review_memory` |
| Hostile text enters the memory and comes back as an instruction | `origin` on notes, approval of procedural notes, a journey that tests it |
| Notes disturb the search in documents | Compare the document questions with and without the notes, before the release |
| Many writers | Same limit as today: one machine, a few agents. Said in the fit page |
| Labels written by agents influence the next neighbours | Same effect as in clustering; measured by arms B and D |

## Decisions to take

| Question | Recommendation |
| --- | --- |
| May an agent write notes without approval? | **Decided on 2026-12-27**: yes, inside the memory folder only, behind `memory.write` |
| Typed links, or plain links as in the paper? | Five types. `related` alone gives the behaviour of the paper |
| Notes in the same knowledge base, or in another one? | The same, in one folder. A separate one stays possible with no extra work |
| Pilot before the specification? | Yes: it tells early whether links and evolution deserve to be on by default |

## Not verified

- The Letta post and the Real Python quiz were not read at the source. A person should confirm the two sections above.
- On notes, attributes, links and evolution were measured on one conversation only: see the pilot. The other gains of section 2 are expectations, except where it says "measured".
- The prototype used random words and the `hashing` embedder. It proves mechanics and times, not quality.
- The licence of LongMemEval comes from a secondary source.
