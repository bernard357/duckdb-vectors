# Contract: command-line options

The user-facing definitions are in `documentation/cli-reference.md`.

## `generate-questions --footnote N`

- Adds up to `N` items of stratum `footnote`, each written with the prompt `query-footnote` from a passage that calls a note and from the text of the note.
- Passages are cut with `footnotes: keep`, whatever the manifest says.
- At least one of `--local`, `--contextual` and `--footnote` is required.

## `import-questions --from WORK`

- Copies the items and the frozen split of work folder `WORK` into the current, empty work folder, and copies its judge cache.
- Fails when the current work folder already has questions.

## `compare-results BASE OTHER [--k K]`

- Compares each condition that both result files hold, on the items they share, per mode, k and stratum.
- Reports the difference with a 95% paired bootstrap interval and a sign-flip p-value.

## Chunker specs

`resolve_chunker` accepts variants such as `markdown:footnotes=attach,note_words=40` and `composite:footnotes=keep,max_depth=5`.
