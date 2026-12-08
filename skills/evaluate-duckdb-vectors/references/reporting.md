# Reporting a campaign

`scripts/summarize_campaign.py` prints this format from `campaign.json`. Keep
it when you write a report by hand.

## The table

One row per scenario, in the order of the campaign, never sorted by gain:

| Scenario | Mode | Failure@10 | Gain | 95% interval | p | p (Holm) | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- |
| breadcrumbs | hybrid | 0.284 | +0.052 | [+0.031, +0.074] | 0.0001 | 0.0003 | counts |
| topics | hybrid | 0.330 | +0.006 | [-0.012, +0.024] | 0.5121 | 1.0000 | no effect shown |

These figures illustrate the layout; they are not measured.

| Verdict | When |
| --- | --- |
| counts | Holm-adjusted p < 0.05 and a positive gain |
| counted loss | Holm-adjusted p < 0.05 and a negative gain |
| not shown after correction | The interval excludes zero, the adjusted p does not pass |
| no effect shown | The interval contains zero |

Then one table per stratum, with the number of questions in it. Read the
stratum the method targets, the contextual one for every annotation.

## The provenance

| Field of `campaign.json` | Report it as |
| --- | --- |
| `reference_set.digest`, `licence`, `questions` | Which questions, under which licence |
| `split`, `split_digest` | Which split, and that it was frozen |
| `backend`, `chunker` | The embedding model and the chunker spec |
| `git.sha`, `git.dirty` | The state of the pages |
| `baseline.manifest`, `manifest_digest` | The baseline |
| `scenarios[].manifest_digest` | Each scenario |
| `vocabularies` | The digests of `.skos.ttl`, `.skos.yaml`, `.topics.yaml` |
| `prompt_versions` | The prompts behind the questions and the judge |
| `tests`, `correction`, `alpha` | The size of the family and its correction |
| `scenarios[].embed_growth` | With `--time-embedding`: the extra time to embed |

## What a sentence of the report looks like

> On 180 contextual test questions, the section context gained +0.088 Pass@20
> [+0.064, +0.112], Holm-adjusted p below 0.05 over 9 tests, reference set
> `<first 16 characters of the digest>`, embedder potion-256.

A result without its interval, its number of questions and its digest is not
reported.
