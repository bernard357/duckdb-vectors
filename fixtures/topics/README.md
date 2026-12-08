# Topics fixture

A replayable example of the topics method. `pages/` holds a curated
`.topics.yaml`, a page that sets its own `topics` in the front matter
(`billing.md`) and a page without them (`shipping.md`). `expected.txt` is the
text each chunk is embedded with under the projection `topics: $.topics[*]`,
which the manifest, `.duckdb-vectors.yaml`, declares.

`billing.md` keeps the topic its front matter names, although the vocabulary
also matches "invoice" in its text: what the page says wins. `shipping.md`
gets its topics from the vocabulary, section by section; the second section
adds `Returns` to the `Shipping` of its title.

Replay it on a copy, with the offline embedder of the manifest:

```shell
cp -r fixtures/topics /tmp/topics && cd /tmp/topics
duckdb-vectors assess-topics pages --check
duckdb-vectors annotate --model fake
duckdb-vectors index
duckdb-vectors search "return label" --output yaml
```

`tests/test_duckdb_vectors_annotation_topics.py` checks `expected.txt`.
