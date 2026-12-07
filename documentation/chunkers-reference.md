---
description: "The chunkers, the MIME dispatch, the chunker contract and the PDF and OCR behaviour."
---
# Chunkers

A chunker splits files into the passages that are embedded and searched. Indexing uses the composite chunker by default. This page lists the chunkers, the MIME dispatch, the contract of a chunker and the PDF and OCR behaviour.

Indexing uses the composite chunker as its default dispatch path. Each chunker claims one or more MIME types: `handles` resolves a path's MIME type via the stdlib `mimetypes.guess_type` and tests membership in the chunker's declared set, so `.md` and `.MD` (both `text/markdown`) route to the same chunker. The registry is contributor-extensible, so you can register your own splitter for other formats or strategies without touching the core:

```python
from duckdb_vectors import register_chunker

register_chunker("mychunker", lambda variant: MyChunker(variant))
```

A chunker owns the folder walk, not just text splitting. The contract has three parts:

- __Traversal__ — `chunk_folder(folder, recursive=True)` walks the tree and yields chunks for every file the chunker claims, setting each chunk's `source` to its path relative to the folder root.
- __Per-file handling__ — a chunker declares a `mimetypes` frozenset of the MIME types it claims (the markdown chunker claims `text/markdown`), and the base `handles(path)` matches a path's MIME type against it; a subclass may still override `handles` when MIME detection is ambiguous. `chunk_file(path)` reads one file and yields its chunks. `chunk(text, source)` stays available for direct text input.
- __Lifecycle hooks__ — three begin/end pairs with no-op defaults fire in a strict nesting order: `begin_indexing` / `end_indexing` wrap a whole run, `begin_folder` / `end_folder` wrap each directory, and `begin_file` / `end_file` wrap each handled file. `end_indexing` always runs, even if indexing raises.

Custom chunkers subclass `FilesystemChunker` and implement only the `mimetypes` declaration and `chunk_file`; the base provides MIME-based matching, the recursive walk, the relative-`source` assignment, and the no-op hooks. The `pdf` chunker is the second consumer: it claims `application/pdf`, loads a local OCR engine once in `begin_indexing`, and emits one chunk per page from `chunk_file` (see [PDF ingestion](#pdf-ingestion)).

| Chunker | MIME type(s) | Use for |
| --- | --- | --- |
| MarkdownChunker | `text/markdown` | heading-scoped sections with word-window splitting |
| PdfChunker | `application/pdf` | per-page text with local OCR for scanned pages |
| CompositeChunker | dispatches by MIME type | default; dispatches a mixed folder to the matching chunker per file in one pass |

The markdown chunker opens one section per heading of level 1 to `max_depth` (3 by default), and its `section_path` is the chain of heading slugs. The text under a deeper heading is appended to the nearest enclosing section, in page order, after a line with that heading's text, so a `####` or `#####` part is indexed and searched with its parent. A page whose first heading is deeper than `max_depth` starts a section at that heading.

The markdown chunker copies a page's front matter into each chunk's metadata, except the reserved `sections` key: a mapping from a `section_path` to metadata for that section's chunks only, merged into them key by key. An entry that matches no section is logged as a warning. The [tagged retrieval guide](tags-reference#how-to-give-each-section-its-own-context) shows how to index it as a tag.

The chunkers also add the reserved keys `document.title`, `document.path` and `section.headings` to the metadata of every chunk. They are defined in the [tags reference](tags-reference#which-keys-are-reserved).

## Heading depth

The markdown chunker opens a section at each heading of level 1 to `max_depth`, 3 by default. The text under a deeper heading goes into its nearest enclosing section. A book with long chapters and many `####` and `#####` headings gets few, very long sections at the default depth, and a contextual tag written for each section has to situate a whole chapter. Set a deeper level in the `chunking` section of the [manifest](manifest-reference):

```yaml
chunking:
  max_depth: 5   # 1 to 6
```

Rebuild the index and generate the contextual tags again after a change: section paths, chunk texts and chunk ids change.

## Footnotes

A footnote qualifies the sentence that calls it, but its definition is often written far from the call, at the end of a section or of the page. Indexed where it is written, the definition and its call can end up in different chunks. So by default the markdown chunker puts the text of each note into every chunk that calls it. Set `footnotes: keep` in the `chunking` section of the [manifest](manifest-reference) to index definitions where they are written:

```yaml
chunking:
  footnotes: attach   # attach (default) or keep
  note_words: 60      # the most words of one note added to a chunk
```

The chunker reads the GFM footnotes of the page: `[^label]` calls and `[^label]:` definitions, with their indented continuation lines and paragraphs. It works on the raw markdown, before the sections are parsed:

- The definition of every called note is taken out of the body. A section that held only definitions is no longer indexed on its own.
- After a section is cut into word windows, each window gets a `Notes:` trailer with the notes of the labels it calls, in the order of their first call. The body keeps its `[^label]` calls, and each trailer line starts with its label, so a reader can match a note to its call.
- A note called from several windows is added to each of them. A note that calls another note brings that note too. A call in a heading adds its note to every window of the section.
- Each note is cut to `note_words` words, so a long note does not hide the body in the embedding. Notes do not count in the word budget of a window.
- A call with no definition is left as it is. A definition that nothing calls stays where it is written. A `[^label]` in fenced code is not a call.

Attaching notes changes the text, the positions and the ids of the chunks, so rebuild the index after you change `footnotes`, and generate the contextual tags again, since a removed notes section no longer has a context.

On a French book of 665 footnotes, `attach` gained about 0.02 of Pass@10 over `keep`, and 0.05 on questions that need a note. 13 of 16 comparisons favoured it, though no single gain survives the correction for multiple tests, and it costs nothing at query time, so it is the default. The [footnotes results](footnotes-results-workbook) give the figures.

## Indexing a mixed folder in one pass

A real folder often mixes formats — some `.md`, some `.pdf`. The composite chunker is the default indexing path, so `index_folder` handles a mixed folder in a single pass with no selector: it dispatches each file to the first registered chunker that claims its MIME type, so markdown files go to the markdown chunker and PDFs go to the PDF chunker, with ids byte-identical to what each chunker would produce on its own.

```python
from duckdb_vectors import VectorStore, index_folder

store = VectorStore(db_path="vectors.duckdb")
report = index_folder(store, "documents", recursive=True)
```

The composite builds its members from every other registered chunker, so coverage grows with the registry. There are two ways to extend format coverage: open a __PR against an existing chunker__ (for example to teach the PDF chunker a new OCR path), or __register a new chunker__ with `register_chunker` for a format no chunker claims yet. A newly registered chunker is picked up by the composite automatically — no extra wiring.

## PDF ingestion

The `pdf` chunker reads a PDF one page at a time. The composite default already dispatches `.pdf` files to it, but you can force PDF-only indexing with the code-level `chunker=` override:

```python
from duckdb_vectors import PdfChunker, VectorStore, index_folder

store = VectorStore(db_path="vectors.duckdb")
report = index_folder(store, "pdfs", chunker=PdfChunker(), recursive=True)
```

Each chunk is page-scoped: `metadata["page"]` carries the 1-based page number and the chunk id is `{source}#p{N}:{pos}`, so re-indexing upserts in place even as pages shift. A page's text is split into the same overlapping word windows the markdown chunker uses, and one chunk is emitted per window.

A born-digital page carries an embedded text layer that is extracted directly. A scanned page has no usable text layer, so when a page's embedded text is shorter than the __min-chars threshold__ (default 16, tunable on the chunker) the page is rasterised and read with a local OCR engine. OCR runs __locally__ through `onnxruntime` — the same runtime `fastembed` already uses — so there is no cloud call on the indexing path. RapidOCR may fetch its ONNX models once on first real use; bake them into your build image to keep indexing self-contained.

To use a different OCR engine, register your own chunker. For example, a Tesseract-backed variant through `pytesseract` is a drop-in alternative you can register yourself:

```python
from duckdb_vectors import register_chunker

register_chunker("pdf-tesseract", lambda variant: MyTesseractPdfChunker())
```

## See also

- [Tags reference](tags-reference): the reserved metadata keys that the chunkers add.
- [Embedders reference](embedders-reference): the other half of indexing.
