# Contract: the `chunking` section of the manifest

The user-facing definition is in `documentation/manifest-reference.md`; this file records the contract that the feature files test.

```yaml
chunking:
  footnotes: attach   # or keep
  note_words: 60      # positive integer
  max_depth: 3        # 1 to 6
```

- The section is optional; without it, every key takes its default.
- An unknown key, a `footnotes` value other than `keep` or `attach`, or a `note_words` below 1 fails at load time with the path of the key.
- `index`, `annotate`, `generate-questions`, `pool-passages`, `judge-passages`, `audit-judge` and `evaluate-retrieval` cut pages with this section.
- Changing the section changes the chunks: rebuild the index.
