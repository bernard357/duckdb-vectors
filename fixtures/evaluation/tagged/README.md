# Tagged reference set

A smoke test for reference sets and campaigns, not a benchmark. It holds 14
questions over the eight pages of `fixtures/tagged/`, written by hand from their
text, with the chunks graded 0, 1 or 2 against each question:

- `local`: 10 questions that one passage answers alone.
- `contextual`: 4 questions on the two refund policies, which differ only by
  the product tier in their front matter. The passage of the other tier is
  graded 0, so a projection that tells the tiers apart shows a gain.

The split is frozen by page: `incident-response.md`, `onboarding.md` and
`pricing.md` are `dev`, the other pages are `test`. The evidence uses the chunk
ids of the default `composite` chunker; another chunking needs another set.

Fourteen questions are too few for any conclusion: a campaign on this set checks
that the commands run and that the files carry their provenance, nothing more.

Replay it on a copy of the pages, with the offline embedder. From a clone of the
repository, run `uv run duckdb-vectors` instead of `duckdb-vectors`:

```bash
cp -r fixtures/tagged /tmp/tagged
printf 'version: 1\nembeddings: local:hashing\n' > /tmp/tagged/.duckdb-vectors.yaml
duckdb-vectors --manifest /tmp/tagged/.duckdb-vectors.yaml evaluate-campaign \
  --reference-set fixtures/evaluation/tagged/reference-set.yaml \
  --scenarios fixtures/scenarios --split all
```

Check it with `duckdb-vectors import-reference-set`, which refuses a set with an
unrated question, a valid question without golden evidence, a duplicate id or
an unknown stratum.
