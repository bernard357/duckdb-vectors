---
name: transcode-to-markdown
license: MIT
description: >
  Convert Word, PowerPoint, RTF and OpenDocument files (.doc, .ppt, .rtf, .docx,
  .odt, .pptx, .odp) into Markdown, and again only when an original changes, so that a folder of reference documents can be indexed and
  searched with duckdb-vectors. Runs Microsoft markitdown on demand with uvx
  (no install), after converting OpenDocument files with LibreOffice.
  Use this whenever the user wants to turn office documents into Markdown,
  prepare a corpus of Word or PowerPoint files for a knowledge base, or index
  documents that duckdb-vectors cannot read directly.
  Triggers on: "convert to markdown", "transcode documents", "docx to
  markdown", "pptx to markdown", "odt to markdown", "odp to markdown",
  "prepare documents for the knowledge base", "markitdown".
  Do NOT use for PDF files (duckdb-vectors indexes them directly), for
  spreadsheets, for scanned documents that need OCR, or for searching an
  existing index (use duckdb-vectors).
---
# Transcode office documents to Markdown
Turn `.docx`, `.odt`, `.pptx` and `.odp` files into Markdown with
[markitdown](https://github.com/microsoft/markitdown), run with `uvx`, so that
`duckdb-vectors index` can split them on headings and search them. This is a
best-effort basic tool: read [Known limits](#known-limits) before promising
anything to the user.
## Prerequisites
- [`uv`](https://docs.astral.sh/uv/) for `uvx`.
- LibreOffice, for `.doc`, `.ppt`, `.rtf`, `.odt` and `.odp` files. Find the `soffice` binary
  first on the `PATH`, then at `/Applications/LibreOffice.app/Contents/MacOS/soffice`
  on macOS. If neither exists, stop and tell the user to install LibreOffice
  (`brew install --cask libreoffice` on macOS), or to export the files to
  `.docx` and `.pptx` themselves.
## Before you convert

`duckdb-vectors` reads `.docx`, `.odt`, `.pptx`, `.odp`, spreadsheets, HTML and PDF
files itself. Leave them to it: put them in the folder of pages as they are. Convert
only the formats that it does not read, `.doc`, `.ppt` and `.rtf`, or the files that
the user wants to correct by hand.
## Convert a folder
Keep the originals in a folder of their own, outside of the folder of pages. Else each
document is indexed twice. Then run the script of this skill:
```shell
$ python3 scripts/transcode.py <originals> <pages>
$ python3 scripts/transcode.py <originals> <pages> --include .docx
```
`--include` adds a format that is read natively, and `--dry-run` writes nothing. Each
page is named after the full name of its file, `report.doc.md`, and says where it comes
from in its front matter: the path of the original, and the hash of its content. This
`origin` is not embedded with the text.

Run the same command again after a change: only the new and changed originals are
converted. Read the report, and tell the user about:

- `corrected`: pages that a person changed by hand, and whose original changed too. The
  script leaves them as they are. Show the difference, and let the user choose.
- `gone`: pages whose original is not there any more. Nothing is deleted: ask the user.
- `native`: files left to `duckdb-vectors`.
- `failed`: files that could not be read, with the reason.
## Convert one file by hand
Pick the command by extension. `<out>` is the Markdown file to write.
```shell
$ uvx --from 'markitdown[docx,pptx]' markitdown <file.docx|file.pptx> -o <out>.md
```
For `.odt` and `.odp`, convert to the matching OOXML format in a scratch
folder first, then run the command above on the result:
```shell
$ soffice --headless --convert-to docx --outdir <scratch> <file.odt>
$ soffice --headless --convert-to pptx --outdir <scratch> <file.odp>
```
## Check the result
Open each output and look for the losses listed below. Report to the user
which files lost what. Do not try to repair them in this version.
## Known limits
Measured on one sample file per format with every element of interest.
| Element | .docx / .odt | .pptx / .odp |
| --- | --- | --- |
| Text blocks | kept | kept, with speaker notes and a `<!-- Slide number: N -->` marker |
| Headings | kept, from styles | slide title becomes `#`, no deeper levels |
| Links | kept | lost |
| Bold and italic | kept | lost |
| Highlighted text | lost, rendered as plain text | lost |
| Tables | kept as pipe tables, merged cells are flattened, header row may be empty | kept as pipe tables, merged cells are flattened |
| Pictures | lost, replaced by a truncated `data:` placeholder | lost, the image links point to files that are not written |
| Diagrams | not converted, they are pictures | not converted, they are pictures |
Other limits:
- PDF files are not converted. markitdown returns flat text without headings,
  links or emphasis, which is no better for chunking than the PDF chunker of
  duckdb-vectors. Index PDFs directly.
- The `.odt` and `.odp` results equal the `.docx` and `.pptx` results, because
  they go through LibreOffice first.
## Privacy
Everything runs on the local machine. Call markitdown on local files only. Do
not enable its cloud options (Azure Document Intelligence, Azure Content
Understanding, LLM image captioning), because they send document content to a
remote service.
## Next step
Index the output folder and search it:
```shell
$ uvx duckdb-vectors index <outdir>
$ uvx duckdb-vectors search "<question>"
```
See the `duckdb-vectors` skill for searching.
