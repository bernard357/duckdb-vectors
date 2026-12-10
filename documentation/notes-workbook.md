---
sidebar_label: Notes
description: "The footnotes that a section calls, put after its chunk: when they help, and what was measured and what was not."
---
# Notes

A footnote often holds the answer: the exception, the source, the date. When the notes are grouped at the end of a page or a chapter, the chunk that calls a note and the note itself end up in different chunks. `duckdb-vectors annotate` writes, for each section, the notes that it calls, and a projection puts them after the chunk. This page says when to use them and what is known of their effect. The [annotations hub](annotations-workbook) compares them with the other methods.

## How do notes work?

For each section of a Markdown page, `annotate` writes `notes`: the GitHub-flavoured footnotes that the section calls, one `[^label]: text` per line, in the order of their first call. It needs no model and runs on every `annotate`. The [tags reference](tags-reference#how-are-breadcrumbs-and-notes-derived) defines the attribute, with its rules for notes that call notes and calls with no definition.

```yaml
# refund-policy.md.sidematter.yaml, excerpt
sections:
  refund-policy/exceptions:
    notes: |-
      [^1]: Except for gift cards, which are never refunded.
```

Notes belong after the text, as a suffix, so the chunk still opens with its own words:

```yaml
suffix:
  fields:
    - "notes: $.notes"
bm25: true
```

An older option of the Markdown chunker, `footnotes: attach`, appended the notes to the chunk text itself. It was removed in favour of the projected suffix, and the [chunkers reference](chunkers-reference#footnotes) says how a manifest that still sets it fails.

## When should I use them?

- The pages use footnotes, and the notes sit far from their calls, at the end of a section or a chapter.
- The failing questions ask about an exception, a source or a definition that a note holds.
- Books and long reports transcoded to Markdown, where the converter keeps the footnotes.

Pages with no footnotes get nothing, at no cost.

## How do I add them?

The [projection procedure](project-tags-in-embeddings-procedure#where-do-the-values-come-from) is the canonical sequence. In short:

1. Run `duckdb-vectors annotate`, which writes the notes with the breadcrumbs, with no model call; add `--no-context` when an `annotation.model` is set and you want no contexts.
2. Add `notes: $.notes` to `suffix.fields`, with `bm25: true`, and run `index`.
3. Run `annotate --check` in review: it lists the pages whose notes changed.

The repository ships the scenarios `fixtures/scenarios/notes.yaml` and `breadcrumbs-notes-context.yaml`. To build questions that need a note, use `generate-questions --footnote N`, as the [evaluation procedure](evaluate-retrieval-procedure#which-questions-to-use) explains.

## What gain can you expect?

__No gain shown on one book.__ The projected suffix was scored once, on the test split of a French book of 268,000 words and 665 footnotes, Pass@10, hybrid search: -0.011 [-0.025, +0.003] with potion-256 and +0.009 [-0.012, +0.031] with mpnet-768, neither counted after correction, as the [footnotes results](footnotes-results-workbook#do-projected-annotations-help-on-this-book) report. Before that, the removed `attach` option put the same notes in the chunk text. On a French book of 268,000 words and 665 footnotes, Pass@10, test split, `attach` against `keep`, 330 questions valid in both:

| Tags | Search | All | Footnote questions |
| --- | --- | --- | --- |
| none | vector | +0.023 [+0.001, +0.045] | +0.040 [-0.012, +0.093] |
| none | hybrid | +0.021 [-0.002, +0.044] | +0.050 [+0.005, +0.100] |
| context | vector | +0.025 [+0.004, +0.046] | +0.041 [-0.015, +0.100] |
| context | hybrid | +0.022 [+0.003, +0.043] | +0.043 [-0.003, +0.093] |

Thirteen of the 16 differences are positive, and the largest is on footnote questions. With Holm over the 16 tests, the smallest adjusted p-value is 0.29, so no single gain is established. The full table, with the local and contextual strata, is in the [footnotes results](footnotes-results-workbook#does-attaching-footnotes-improve-retrieval).

Both runs are on the same book, so treat the notes as a cheap hypothesis: they cost nothing and did no measurable harm, and a corpus whose answers sit in footnotes may still show a gain.

## What does it cost?

| Item | Measured |
| --- | --- |
| Model calls | None |
| Time to embed | Not measured for the suffix; it lengthens only the chunks that call a note |
| Re-runs | `annotate` refreshes every page in seconds |

## What are the limits?

- __GitHub-flavoured footnotes only.__ A note written as a superscript number, or as a plain list at the end of the page, is not recognized. Check the output of your converter.
- __Long notes.__ A section that calls many notes gets a long suffix, which may push past the input window of the model. The `tags` report warns about it.
- __One book.__ The evidence above is for one book, in French, and shows no gain.

## Next steps

- Project them with the [projection procedure](project-tags-in-embeddings-procedure).
- Measure them with a campaign, as the [evaluation workbook](evaluation-workbook#how-does-a-campaign-run) explains.
- Put the headings before the chunk with the [breadcrumbs page](breadcrumbs-workbook).
