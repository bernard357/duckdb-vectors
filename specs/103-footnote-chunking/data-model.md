# Data model: Footnote chunking

## Footnotes

In `src/duckdb_vectors/chunkers/footnotes.py`, the notes taken out of one page.

| Field | Type | Meaning |
| --- | --- | --- |
| `notes` | `dict[str, str]` | Text of each called note, by label, on one line |
| `called` | `set[str]` | Labels called in prose, outside fenced code |

A `Footnotes` is false when it holds no note, so that a page without notes is chunked as before.

## Trailer

Not a model: a block of text appended to a window.

```text
Notes:
[^label]: first note_words words of the note
```

Each label comes once, heading calls first, then in order of first call in the window, then the notes those notes call.

## ChunkingConfig

In `src/duckdb_vectors/manifest.py`, the `chunking` section of the manifest. Unknown keys fail with their path.

| Field | Type | Default | Rule |
| --- | --- | --- | --- |
| `footnotes` | `"keep"` or `"attach"` | `"attach"` | |
| `note_words` | `int` | 60 | at least 1 |
| `max_depth` | `int` | 3 | between 1 and 6 |

`spec()` gives the chunker spec for `resolve_chunker`, writing only the options that differ from the defaults; `options()` gives them as keyword arguments.

## Validation item, footnote stratum

In `src/duckdb_vectors/evaluation/validation.py`, an item of stratum `footnote` adds two fields to the existing item.

| Field | Type | Meaning |
| --- | --- | --- |
| `note` | `str` | Text of the note the question was written from |
| `source_grade` | `int \| None` | Grade of the call and the whole note, judged together |

Its origin holds the chunk of the call and the chunk of the definition, one chunk when they are the same. The item is valid when `source_grade` is 1 or more.

## Import of a work folder

`import_set` copies items and the frozen split into an empty work folder and resets `origin`, `confuser`, `golden`, `alternatives`, `pooled` and `grades`, which name chunks of another chunking. `copy_cache` copies the judge cache, keyed on prompt, model and texts.
