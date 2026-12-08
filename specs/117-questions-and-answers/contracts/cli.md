# Contract: commands and conversion script

Every command takes the global `--manifest`, and `--output text|json` where it emits a summary. Exit status: 0 on success, 1 on a refused or failed check, 2 on a usage error, as elsewhere in the CLI.

## Where the questions come from

`evaluate-retrieval` and `evaluate-campaign` read the file given with `--reference-set`. Without the option, they read `<pages>/.questions-and-answers.yaml`. Only when that file is missing does `evaluate-retrieval` fall back to `<work>/validation.json`, so the data sets that keep their work folders run as today.

## `check-questions-and-answers` (new command)

```text
duckdb-vectors [--manifest M] check-questions-and-answers [FILE] [--output text|json]
```

- `FILE` defaults to `<pages of M>/.questions-and-answers.yaml`; pages are read from the folder of `FILE`.
- Lists each stale question with its missing quote; exit 1 if any, 0 otherwise. A version 1 file is refused, exit 2: it has no quotes to check.

## `evaluate-retrieval` (changed)

- New option `--reference-set FILE`; default and fallback as above. Nothing found: exit 2, naming the places looked at.
- The result file gains `questions_from: {path, version, digest}` and `excluded: {stale: [ids], unreachable: [ids]}`, and the summary prints their counts.
- No scored question left in the split: exit 2, naming how many were stale and unreachable.

## `evaluate-campaign` (changed)

- `--reference-set` becomes optional, defaulting to `<pages>/.questions-and-answers.yaml`; no fallback to `validation.json`, since a campaign needs a rated set.
- `campaign.json` gains `questions_from` and `excluded`, as above.

## `index` (unchanged)

- No chunk comes from `.questions-and-answers.yaml`.

## `scripts/convert_questions_and_answers.py` (one-off script)

Not a CLI command: it migrates questions judged by chunk id, and has no use once the stores carry their file.

```text
python -m scripts.convert_questions_and_answers
    --manifest M                   # pages and chunking the chunk ids belong to
    [--from FILE_OR_WORK_FOLDER]   # default: the work folder of M
    [--to FILE]                    # default: <pages of M>/.questions-and-answers.yaml
    [--licence ID]                 # required from a work folder; from the file otherwise
    [--force] [--dry-run]
```

- Resolves every chunk id of the source with the pages and `chunking` of `M`; an id that does not resolve stops the script, exit 2, naming the question.
- Writes a version 2 file; refuses an existing `--to` without `--force` (exit 1, nothing written); `--dry-run` writes nothing.
- Prints the [conversion summary](../data-model.md#conversion-summary); stale questions are measured against the folder of `--to`.
- Calls no model.
