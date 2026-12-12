# Tagged reference set (legacy)

`reference-set.yaml` is a version 1 reference set, kept only as an input for
the tests that check a version 1 file is refused. Version 1 is no longer read:
its evidence names chunk ids, which hold for one chunking only.

The current smoke test is `fixtures/tagged/.questions-and-answers.yaml`: 14
questions over the eight pages of `fixtures/tagged/`, one YAML document per
question, with quoted evidence graded 0, 1 or 2. Ten are `local` (one passage
answers them) and four are `contextual` (the two refund policies differ only by
the product tier, so a projection that tells them apart shows a gain). The split
is frozen by page: `incident-response.md`, `onboarding.md` and `pricing.md` are
`dev`, the others `test`.

Fourteen questions are too few for any conclusion: a campaign on this set checks
that the commands run and that the files carry their provenance, nothing more.

Replay it on a copy of the pages, with the offline embedder. From a clone of the
repository, run `uv run duckdb-vectors` instead of `duckdb-vectors`:

```bash
cp -r fixtures/tagged /tmp/tagged
printf 'version: 1\nembeddings: local:hashing\n' > /tmp/tagged/.duckdb-vectors.yaml
duckdb-vectors --manifest /tmp/tagged/.duckdb-vectors.yaml lint-questions \
  --file /tmp/tagged/.questions-and-answers.yaml
duckdb-vectors --manifest /tmp/tagged/.duckdb-vectors.yaml evaluate-campaign \
  --file /tmp/tagged/.questions-and-answers.yaml \
  --scenarios fixtures/scenarios --split all
```
