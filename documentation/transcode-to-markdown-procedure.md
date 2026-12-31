---
description: "Convert Word and PowerPoint files to Markdown, then index them with duckdb-vectors."
level: beginner
time: 10 minutes
path: CLI
---

# Index Word and PowerPoint files

Here we convert a folder of office documents (`.docx`, `.odt`, `.pptx`, `.odp`) into Markdown, then index the result with `duckdb-vectors`. Conversion is done by [markitdown](https://github.com/microsoft/markitdown), run on demand with `uvx`, so nothing is installed. The same steps are packaged as the agent skill `skills/transcode-to-markdown`, which an agent can follow on its own.

This is a basic, best-effort path. Headings, text, tables and, for Word files, links and bold are kept. Highlights and pictures are lost. See [Known limits](#known-limits).

PDF files are not part of this procedure. `duckdb-vectors` indexes them directly, and markitdown returns flat text without headings for them.

The six formats covered here (`.docx`, `.odt`, `.pptx`, `.odp` and, for native ingestion, `.xlsx`, `.ods`) can now be indexed directly by `duckdb-vectors` itself with its built-in office readers (see [Office ingestion](chunkers-reference#office-ingestion)). This procedure remains useful for legacy formats (`.doc`, `.xls`, `.ppt`), for RTF, and when you want Markdown files as the durable intermediate.

## What do you need?

You need [`uv`](https://docs.astral.sh/uv/). For `.odt` and `.odp` files you also need LibreOffice, whose `soffice` command converts them to Word and PowerPoint formats first. On macOS, install it with `brew install --cask libreoffice`. The binary sits at `/Applications/LibreOffice.app/Contents/MacOS/soffice` and is usually not on your `PATH`.

## Step 1: convert OpenDocument files

Skip this step if you only have `.docx` and `.pptx` files.

```shell
$ mkdir -p scratch
$ soffice --headless --convert-to docx --outdir scratch my-report.odt
$ soffice --headless --convert-to pptx --outdir scratch my-slides.odp
```

## Step 2: convert to Markdown

Run markitdown on each file. The output is named after the full file name, so that `report.docx` and `report.odt` do not overwrite each other.

```shell
$ mkdir -p knowledge
$ for f in documents/*.docx documents/*.pptx scratch/*.docx scratch/*.pptx; do
>   uvx --from 'markitdown[docx,pptx]' markitdown "$f" -o "knowledge/$(basename "$f").md"
> done
```

## Step 3: index and search

```shell
$ uvx duckdb-vectors index knowledge
$ uvx duckdb-vectors search "your question"
```

`index` covers the sub-folders too. Each result carries the heading of its section, because Word headings and slide titles become Markdown headings, and chunks are split on them. A table stays in one chunk.

## Known limits

| Element | .docx and .odt | .pptx and .odp |
| --- | --- | --- |
| Text blocks | kept | kept, with speaker notes |
| Headings | kept | slide title only |
| Links | kept | lost |
| Bold and italic | kept | lost |
| Highlighted text | lost | lost |
| Tables | kept, merged cells flattened | kept, merged cells flattened |
| Pictures and diagrams | lost | lost |

Everything runs on your machine. Do not enable the cloud options of markitdown, which send content to a remote service.

## How do I convert again after a change?

The skill has a script that remembers where each page comes from. It needs Python only, and runs the converters above:

```shell
$ python3 skills/transcode-to-markdown/scripts/transcode.py documents knowledge --include .docx
```

Keep the two folders apart: an original beside its page is a copy, and `duckdb-vectors explore --profile` reports it. Each page has the path and the hash of its original in its front matter, under `origin`. They are not embedded with the text. Run the command again, and only the new and changed originals are converted. A page that you corrected by hand is never replaced, and no page is deleted: the report names them under `corrected` and `gone`.

By default, the script converts only `.doc`, `.ppt` and `.rtf`, which `duckdb-vectors` does not read. `--include` adds another format.

## Next steps

- [Build a knowledge base](build-knowledge-base-procedure): the full procedure around this step.
- [Inspect a knowledge base](inspect-knowledge-base-procedure): check what the index holds.
- [Chunkers reference](chunkers-reference): how files are split.
