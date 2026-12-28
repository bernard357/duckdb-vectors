# Plan of the measures: attributes on more conversations, then links

**Date**: 2026-12-27 | **Ticket**: [#176](https://github.com/bernard357/duckdb-vectors/issues/176), section "Campaign" | **Status**: measure 1 done on 2026-12-28, see [Results](#results). Measure 2 stopped at its first step, by its rule

This plan covers the two open measures of the issue. It follows the [pilot](../176-agentic-memory/roadmap.md#pilot-results), which ran on one conversation, and the [evaluation standard](../../documentation/evaluation-workbook.md).

## Questions

1. **Attributes.** Do keywords, tags and a context help to find notes, on other conversations and with a second embedding model? Notes have them today.
2. **Links.** Do links help on questions that need several notes, once the candidates are better? `recall` lists the links of a note today, but does not follow them. Only a clear yes is a reason to build it.

## What we know already, for free

Run on 2026-12-27 on the pilot conversation, `conv-26`, with the paid answers of the pilot and no new call. These numbers served to write this plan, so they prove nothing by themselves.

### A second embedding model

Share of the evidence returned. A is the text alone, B has the attributes:

| Model | Tokens | Questions | A | B | Gain, 95% interval |
| --- | --- | --- | --- | --- | --- |
| Default, potion | 500 | All, 196 | 0.553 | 0.687 | +0.134 [+0.081, +0.187] |
| Default, potion | 500 | Multi-hop, 31 | 0.255 | 0.341 | +0.086 [-0.008, +0.188] |
| `embeddinggemma-300m` | 500 | All, 196 | 0.662 | 0.754 | +0.091 [+0.043, +0.142] |
| `embeddinggemma-300m` | 500 | Multi-hop, 31 | 0.398 | 0.427 | +0.030 [-0.075, +0.134] |
| `embeddinggemma-300m` | 1,000 | Multi-hop, 31 | 0.618 | 0.583 | -0.035 [-0.108, +0.040] |

- Attributes help less with a stronger model. They may not help it on multi-hop questions.
- The stronger model without attributes (0.662) comes close to the default one with them (0.687). It costs no call to a language model, but it is slower: 34 s against 4 s to index 419 notes.
- The potion numbers differ from those of the pilot by 0.02 at most. The cause was not looked for, so both arms are always scored again with the same code.

### The room for links

Arm C of the pilot, with other links, on the default model. Same number of tokens for all:

| Links | Multi-hop, 500 | All, 500 | Multi-hop, 1,000 | All, 1,000 |
| --- | --- | --- | --- | --- |
| None (B) | 0.341 | 0.687 | 0.489 | 0.796 |
| The two nearest notes, without a model | 0.360 | 0.692 | 0.497 | 0.803 |
| Chosen by the model in the pilot | 0.366 | 0.687 | 0.556 | 0.819 |
| Perfect, among 16 candidates | 0.500 | 0.714 | 0.597 | 0.815 |
| Perfect, all pairs | 0.548 | 0.719 | 0.691 | 0.820 |

"Perfect" links join exactly the notes that a question needs. No model can do better, so this is the ceiling.

- There is room on multi-hop questions: +0.16 with 16 candidates. Over all questions, it is +0.03 at most.
- Links without a model gain almost nothing. The choice matters.

### Better candidates

Pairs of notes needed by one question, out of 75, that the candidates of the later note contain:

| Candidates | Nearest by vectors | Hybrid search | Half each |
| --- | --- | --- | --- |
| 8, as in the pilot | 30 | 32 | 24 |
| 16 | 40 | 37 | 38 |
| 32 | 56 | 47 | 44 |

More candidates help, and another way to choose them does not. But the pilot linked only 7 pairs of the 31 that its candidates had: **the prompt loses more than the candidates do**.

## Data

| Part | Conversations | Notes | Questions | Multi-hop | Use |
| --- | --- | --- | --- | --- | --- |
| Pilot | conv-26 | 419 | 199 | 32 | Choose the prompt of links |
| Development | conv-30, conv-41 | 1,032 | 298 | 42 | Check the choice |
| Test | conv-42, 43, 44, 47, 48, 49, 50 | 4,431 | 1,489 | 208 | Scored once |

Questions without a valid evidence are left out, as in the pilot. The split is the order of the file, and was set before any score on the other nine conversations.

LoCoMo is under CC BY-NC 4.0, for non-commercial use. The data, the scripts and the answers stay in `pot42/fixtures/locomo-pilot/`. Only results come here.

## Measure 1: attributes

- **Arms**: A and B, as in the pilot. Same writer, Claude Haiku 4.5, which never sees a question, and the same prompt.
- **Models**: the default one, and `local:google/embeddinggemma-300m`. The second one is on the computer already.
- **Main measure**: share of the evidence returned within 500 tokens, over all questions of the test part.
- **Also reported**: 1,000 tokens, the five types of questions, and the number of tokens of the 8 notes that `recall` returns by default.
- **Statistics**: paired differences, resampled 10,000 times **by conversation**, since the questions of one are not independent. Holm correction over the two models.

| Result on the test part | Decision |
| --- | --- |
| Gain shown with both models | Attributes stay the default. The documentation gives both numbers |
| Gain shown with the default model only | They stay the default, and the documentation says that a stronger model needs them less |
| Gain not shown with the default model | They stay for filters, and are no longer projected by default |

"Shown" means an interval above zero and an adjusted p-value under 0.05.

## Measure 2: links

Each step can stop the measure.

1. **Prompt, on conv-26.** Two prompts, with 16 candidates by vectors: one less strict, one that asks which notes a question could need together. They run on about 120 notes: the later note of each needed pair, and as many random ones. The better one then runs on the whole conversation. Go on if C gains at least +0.05 over B on multi-hop questions at 500 tokens, loses nothing over all questions, and costs at most 0.004 USD for each note. The pilot cost 0.009, most of it for 1,500 tokens of output for each note.
2. **Check, on conv-30 and conv-41.** No change of the prompt any more. Go on if the gain on multi-hop questions is above zero and nothing is lost over all.
3. **Test, on the seven conversations.** C against B on multi-hop questions within 500 tokens, resampled by conversation.

| Result on the test part | Decision |
| --- | --- |
| Gain shown on multi-hop, and no loss over all questions | Specify how `recall` follows links |
| Anything else | `recall` does not follow links, and the item is closed with its numbers |

**What the test can see**: the pilot gives a spread of 0.22 for a difference on one question. With 208 questions, and some dependence between those of one conversation, a gain of about 0.05 to 0.06 is visible. The ceiling is about 0.16. A smaller gain would stay "not shown", and would not be worth a new feature.

## Cost

From the pilot: 0.0021 USD for each note with attributes, 0.0087 with links. A program stops each step at its limit.

| Step | Notes | Expected | Limit | Needs |
| --- | --- | --- | --- | --- |
| 1a. Attributes, development | 1,032 | 2.2 USD | 2.6 USD | |
| 1b. Attributes, test | 4,431 | 9.3 USD | 10.4 USD | 1a without a problem |
| 2a. Prompt of links, conv-26 | about 660 | 3 to 4 USD | 4.5 USD | |
| 2b. Links, development | 1,032 | 4.1 USD | 4.5 USD | 1a, and 2a passed |
| 2c. Links, test | 4,431 | 17.7 USD | 19 USD | 1b, and 2b passed |
| **Attributes only** | | **11.5 USD** | **13 USD** | |
| **Everything** | | **about 37 USD** | **41 USD** | |

The expected cost of 2b and 2c holds only if step 2a brings a note to 0.004 USD. If not, the measure stops there.

The scores need no paid call. With the second model, they take one to two hours of processor.

## Order

1. Write the scripts for several conversations, with the cost limit, and replay `conv-26` from the saved answers: same numbers as above, no call.
2. Write the rules of this plan in `REGISTERED.md`, before the first call.
3. 1a, then 1b, then the scores. **This closes the first item of the issue.**
4. 2a, then a decision by the maintainer on 2b and 2c. **A stop at any step closes the second item**, with its numbers.
5. Publish the results here and in the roadmap, good or bad, and correct the documentation if a default changes.

## Results

### Measure 1, attributes, 2026-12-28: shown with both models

The rules were written in `REGISTERED.md` before the first paid call, and none changed. A replay of the pilot conversation gave the numbers of this plan again, without a call. The seven test conversations were scored once: 4,431 notes and 1,479 questions, since 10 have no valid evidence.

Share of the evidence returned within 500 tokens, on the test part:

| Model | A: text only | B: with attributes | Gain, 95% interval | t interval of the 7 gains | Adjusted p |
| --- | --- | --- | --- | --- | --- |
| Default, potion | 0.561 | 0.701 | +0.140 [+0.130, +0.151] | [+0.126, +0.154] | 0.0004 |
| `embeddinggemma-300m` | 0.670 | 0.784 | +0.114 [+0.092, +0.134] | [+0.080, +0.144] | 0.0004 |

The gain is above zero in each of the seven conversations: from +0.123 to +0.160 with the default model, and from +0.066 to +0.157 with the other one.

**Decision, by the rule: attributes stay the default.**

The other measures were registered without a claim. Gains by type of question, within 500 tokens:

| Questions | Number | Default model | `embeddinggemma-300m` |
| --- | --- | --- | --- |
| Multi-hop | 205 | 0.257 to 0.381 | 0.391 to 0.480 |
| Temporal | 230 | 0.609 to 0.765 | 0.733 to 0.819 |
| Open domain | 70 | 0.343 to 0.378 | 0.425 to 0.471 |
| Single-hop | 640 | 0.655 to 0.794 | 0.780 to 0.911 |
| Adversarial | 334 | 0.578 to 0.741 | 0.636 to 0.766 |

- **The early sign on multi-hop questions was wrong.** On the pilot and the development conversations, the stronger model seemed to gain little or nothing on them. On the test part, it gains +0.089 [+0.058, +0.120].
- **Open domain questions show no clear gain** within 500 tokens, with either model.
- **With the 8 notes that `recall` returns by default**, about 300 to 350 tokens here, the gain is +0.143 and +0.108. Within 1,000 tokens, it is +0.139 and +0.103.
- **Attributes and a stronger model add up.** The default model with attributes (0.701) is a little above the stronger one without them (0.670). Both together reach 0.784.
- **Multi-hop questions stay the weak point**: at best, half of their evidence is returned. This is the room that links aim at.

On the two development conversations, the gains were +0.095 and +0.081 over 298 questions.

**Cost**: 10.58 USD for 5,463 notes and 554 calls, 0.0019 USD for each note. No call failed, and no note was left without attributes.

### Measure 2, links, 2026-12-28: stopped at step 2a

The rules were written in `REGISTERED-links.md` before the first call. One thing changed from this plan, before any call: both prompts ran on all the notes of `conv-26` instead of a sample, because turning off the hidden reasoning of the writer made a note cheaper. The candidates were the 16 nearest earlier notes.

C against B on the default model, with the same number of tokens:

| Links | Number | Needed pairs linked, of 75 | Multi-hop, 500 tokens | All, 500 tokens | Multi-hop, 1,000 tokens |
| --- | --- | --- | --- | --- | --- |
| Prompt `loose`: anything that helps to understand | 1,197 | 17 | -0.016 [-0.086, +0.048] | -0.013 [-0.042, +0.014] | +0.011 [-0.048, +0.070] |
| Prompt `together`: what one question could need | 1,050 | 15 | -0.013 [-0.081, +0.054] | -0.005 [-0.031, +0.021] | +0.032 [-0.027, +0.097] |
| Pilot, 8 candidates and a strict prompt | 541 | 6 | +0.024 [-0.062, +0.113] | +0.000 [-0.033, +0.033] | +0.067 [+0.005, +0.132] |
| Perfect, among the 16 candidates | 40 | 40 | +0.159 [+0.065, +0.255] | +0.028 [-0.006, +0.060] | +0.108 [+0.030, +0.196] |

| Rule to go on, for the better prompt | Limit | Result | Met |
| --- | --- | --- | --- |
| Multi-hop, 500 tokens | +0.05 | -0.013 | No |
| All questions, 500 tokens | 0 | -0.005 | No |
| Cost of a note | 0.004 USD | 0.0024 USD | Yes |

**Decision, by the rule: stop. `recall` does not follow links**, and the other conversations are not tested.

- **More links find more needed pairs, and still do not help.** About 1 link in 70 joins two notes that a question needs. The others take the place of notes that the search had ranked well.
- **The writer cannot know the questions.** The perfect links are chosen with the answers in hand. This gap may be why none of the three prompts comes close to them.
- **With `embeddinggemma-300m`**, the prompt `together` gains +0.075 [-0.003, +0.156] on multi-hop questions within 500 tokens, and +0.011 within 1,000. This was registered without a claim, and its interval includes zero.
- About 1 answer in 10 named a note that was not a candidate. These links were left out.

This says that links written in advance do not improve the search here. It does not say that links are useless: `supersedes` still tells which fact is current, and an agent can read the links that `recall` lists.

**Cost**: 2.05 USD for 106 calls, of the 4.50 allowed. No call failed.

## Limits

- LoCoMo has conversations between two friends. Notes of a coding agent are different, and shorter on small talk.
- The measure is the evidence returned, not the quality of an answer.
- One writer of notes. A stronger one could write better attributes or better links, for more money.
- Links were tested on one conversation, with 31 multi-hop questions. A small gain would not be visible there.
- With seven conversations, the intervals are rough.
- LoCoMo is public since 2024, so the writer may have seen it in its training.
