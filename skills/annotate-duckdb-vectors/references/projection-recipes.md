# Projection recipes

A projection decides where an annotation goes when a chunk is embedded: before
the text (`prefix`), after it (`suffix`), and in the keyword index (`bm25`).
The [tags reference](https://bernard357.github.io/duckdb-vectors/tags-reference)
defines the syntax; these are the forms that work.

## Field per method

| Method | Field | Default side |
| --- | --- | --- |
| Title | `title: $.document.title` | prefix |
| Path | `path: $.document.path` | prefix |
| Breadcrumbs | `breadcrumbs: $.breadcrumbs` | prefix |
| Notes | `notes: $.notes` | suffix |
| Section context | `context: $.retrieval.context` | prefix |
| Topics | `topics: $.topics[*]` | prefix |
| SKOS labels | `concepts: $.skos.labels[*]` | prefix |
| SKOS hierarchy | `broader: $.skos.broader[*]`, `narrower: $.skos.narrower[*]` | suffix |

A list needs `[*]`: it joins the items with commas. `$.topics` without it
embeds the JSON list, brackets and quotes included.

## In the manifest

```yaml
prefix:
  fields:
    - "breadcrumbs: $.breadcrumbs"
    - "context: $.retrieval.context"
suffix:
  fields:
    - "notes: $.notes"
bm25: true
```

The order of the list is the order of the lines in the prefix.

## On the command line

```shell
duckdb-vectors index \
  --prefix-field "breadcrumbs: $.breadcrumbs" \
  --suffix-field "notes: $.notes" \
  --bm25
```

## As a scenario of a campaign

A scenario manifest holds only `prefix`, `suffix` and `bm25`; the baseline
manifest owns `pages`, `work`, `embeddings`, `chunking` and `annotation`, and a
scenario that sets one of them to another value is refused.
`scripts/write_scenarios.py` writes them.

## Rules of thumb

- Keep `bm25: true`: in the published runs the keyword index carried a large
  share of the gain.
- Put what situates the chunk before it, and what completes it, such as notes
  or broader concepts, after it.
- Keep the prefix short. Models cut their input, 512 tokens for every fastembed
  model, and a long prefix pushes the end of the chunk out of the window.
  `scripts/inspect_annotations.py` estimates the longest text.
- Leave `skos.related` out at first: association is not hierarchy.
