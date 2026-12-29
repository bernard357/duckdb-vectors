---
description: "The chunkers, the MIME dispatch, the chunker contract and the PDF and OCR behaviour."
budget: 3600
---
# Chunkers

A chunker splits files into the passages that are embedded and searched. Indexing uses the composite chunker by default. This page lists the chunkers, the MIME dispatch, the contract of a chunker and the PDF and OCR behaviour.

Indexing uses the composite chunker as its default dispatch path. Each chunker claims one or more MIME types: `handles` resolves a path's MIME type via the stdlib `mimetypes.guess_type` and tests membership in the chunker's declared set, so `.md` and `.MD` (both `text/markdown`) route to the same chunker. The registry is contributor-extensible, so you can register your own splitter for other formats or strategies without touching the core:

```python
from duckdb_vectors import register_chunker

register_chunker("mychunker", lambda variant: MyChunker(variant))
```

A chunker owns the folder walk, not just text splitting. The contract has three parts:

- __Traversal__ — `chunk_folder(folder, recursive=True)` walks the tree and yields chunks for every file the chunker claims, setting each chunk's `locator` from its path relative to the folder root.
- __Per-file handling__ — a chunker declares a `mimetypes` frozenset of the MIME types it claims (the markdown chunker claims `text/markdown`), and the base `handles(path)` matches a path's MIME type against it; a subclass may still override `handles` when MIME detection is ambiguous. `chunk_file(path)` reads one file and yields its chunks. `chunk(text, source)` stays available for direct text input.
- __Lifecycle hooks__ — three begin/end pairs with no-op defaults fire in a strict nesting order: `begin_indexing` / `end_indexing` wrap a whole run, `begin_folder` / `end_folder` wrap each directory, and `begin_file` / `end_file` wrap each handled file. `end_indexing` always runs, even if indexing raises.

Custom chunkers subclass `FilesystemChunker` and implement only the `mimetypes` declaration and `chunk_file`; the base provides MIME-based matching, the recursive walk, the relative path of each chunk, and the no-op hooks. The `pdf` and `text` chunkers are the other consumers: `pdf` claims `application/pdf`, loads a local OCR engine once in `begin_indexing`, and emits one chunk per page from `chunk_file` (see [PDF ingestion](#pdf-ingestion)); `text` claims the text-family types and keeps structural blocks together (see [Text ingestion](#text-ingestion)). When a file cannot be read, let `chunk_file` raise: the report names the file as unreadable, and its stored chunks stay. If it yields nothing instead, they are removed.

| Chunker | MIME type(s) | Use for |
| --- | --- | --- |
| MarkdownChunker | `text/markdown` | heading-scoped sections with word-window splitting |
| PdfChunker | `application/pdf` | per-page text with local OCR for scanned pages |
| TextChunker | `text/plain`, `text/csv` | structural blocks with word-window splitting |
| HtmlChunker | `text/html`, `application/xhtml+xml`, `.html`, `.htm`, `.xhtml` | HTML and XHTML pages, boilerplate dropped and converted to Markdown sections |
| MailChunker | `message/rfc822`, `application/mbox` | `.eml`, Maildir, mbox and `.msg`: one document per message |
| OfficeChunker | `.docx`, `.xlsx`, `.pptx`, `.odt`, `.ods`, `.odp` (suffix) | Word, Excel, PowerPoint and OpenDocument through native readers |
| CompositeChunker | dispatches by MIME type | default; dispatches a mixed folder to the matching chunker per file in one pass |

The markdown chunker opens one section per heading of level 1 to `max_depth` (3 by default), and its `section_path` is the chain of heading slugs. The text under a deeper heading is appended to the nearest enclosing section, in page order, after a line with that heading's text, so a `####` or `#####` part is indexed and searched with its parent. A page whose first heading is deeper than `max_depth` starts a section at that heading.

The text before the first heading, or of a page without heading, has an empty `section_path` and takes `document.title` as its `title`. Above a heading, its positions are below 0, such as `guide.md:-1`, so it never changes the ids of the sections.

The markdown chunker copies a page's front matter into each chunk's metadata, except the reserved `sections` key: a mapping from a `section_path` to metadata for that section's chunks only, merged into them key by key. An entry that matches no section is logged as a warning. The [tagged retrieval guide](tags-reference#how-to-give-each-section-its-own-context) shows how to index it as a tag.

The chunkers also add the reserved keys `document.title`, `document.locator` and the deprecated `document.path` to the metadata of every chunk. They are defined in the [tags reference](tags-reference#which-keys-are-reserved).

## Reassembling chunks

A chunk is made for retrieval, not for reconstruction, so joining the chunk texts does not give the source file back in general. A short, plain file can come back exactly; the matrix describes the general case:

| Chunker | Join of the chunk texts | Known inverse | What is lost |
| --- | --- | --- | --- |
| `markdown` | not equal in general | de-overlap each section | heading lines (kept in `title` and `section_path`), frontmatter (kept in the chunk metadata), Markdown rendered to plain text, whitespace inside a windowed body, section boundaries (kept in `section_path`) |
| `text` | not equal in general | de-overlap a single block; join short blocks with a blank line | blank-line separators, leading and trailing whitespace, CRLF, whitespace inside a windowed block |
| `pdf` | not equal in general | de-overlap each page | page boundaries (kept in the `page` metadata), running headers and footers when dropped, OCR variance, text-extraction artefacts |
| `office` | not equal in general | as `markdown` on the converted document | office layout, pictures and styling lost by the conversion |
| `composite` | as the file's chunker | as the file's chunker | dispatch adds nothing |

The known inverse is exact where the grouping is known. With an overlap of `N` words, take the first window whole and drop the first `N` words of every following window: the result is the source with its whitespace normalized to single spaces. It needs `N` to be smaller than `target_words`, which is why the chunkers reject a larger overlap. Group the PDF chunks by `metadata["page"]` and the Markdown chunks by `metadata["section_path"]` before de-overlapping. The text chunker carries no block key, so its inverse is exact for a single block; across blocks, join the chunks of each unwindowed block with a blank line.

The source text of the matrix is the raw Markdown file for `markdown`, the decoded file text for `text`, and the extracted page text before windowing for `pdf` (never the PDF bytes). Frontmatter and headings are not discarded, they move to the metadata; a consumer that needs them reads the chunk metadata rather than the text.

Lossless reassembly is the default for text and Markdown, and documented as lossy for PDF. The `chunking.overlap_words` key of the [manifest](settings-reference) defaults to 0, which makes the windows disjoint; a positive value trades exact reassembly for shared context between windows:

```yaml
chunking:
  overlap_words: 40
```

`target_words` stays at 300 and is not a manifest key, so `overlap_words` takes 0 to 299.

## Heading depth

The markdown chunker opens a section at each heading of level 1 to `max_depth`, 3 by default. The text under a deeper heading goes into its nearest enclosing section. A book with long chapters and many `####` and `#####` headings gets few, very long sections at the default depth, and a contextual tag written for each section has to situate a whole chapter. Set a deeper level in the `chunking` section of the [manifest](settings-reference):

```yaml
chunking:
  max_depth: 5   # 1 to 6
```

Rebuild the index and generate the contextual tags again after a change: section paths, chunk texts and chunk ids change.

## Footnotes

The markdown chunker indexes a GFM footnote where it is written: calls and definitions stay in the text of their chunks. A note is often defined far from the sentence that calls it, so `duckdb-vectors annotate` copies the notes that each section calls into the `notes` attribute of that section, in its sidematter. Declare `suffix.fields: ["notes: $.notes"]` in the [manifest](settings-reference) to embed them after the text of every window of the section. The [tags reference](tags-reference#how-are-breadcrumbs-and-notes-derived) gives the rules.

The options `footnotes` and `note_words` were removed. A chunker spec or a manifest that still sets one fails with a message that names `suffix.fields`. The [footnotes results](https://github.com/bernard357/duckdb-vectors/blob/main/specs/103-footnote-chunking/footnotes-results-workbook.md) measured the old trailer, which appended the notes to the chunk text.

## Indexing a mixed folder in one pass

A real folder often mixes formats — some `.md`, some `.pdf`, some `.txt`. The composite chunker is the default indexing path, so `index_folder` handles a mixed folder in a single pass with no selector: it dispatches each file to the first registered chunker that claims its MIME type, so markdown files go to the markdown chunker, PDFs go to the PDF chunker, and plain text files go to the text chunker, with ids byte-identical to what each chunker would produce on its own.

```python
from duckdb_vectors import VectorStore, index_folder

store = VectorStore(db_path="vectors.duckdb")
report = index_folder(store, "documents", recursive=True)
```

The composite builds its members from every other registered chunker, so coverage grows with the registry. There are two ways to extend format coverage: open a __PR against an existing chunker__ (for example to teach the PDF chunker a new OCR path), or __register a new chunker__ with `register_chunker` for a format no chunker claims yet. A newly registered chunker is picked up by the composite automatically — no extra wiring.

## Text ingestion

The `text` chunker reads `text/plain` and `text/csv` files as UTF-8, replacing undecodable bytes instead of failing. It keeps blank-line-separated blocks together, never splits a fenced code block on its inner blank lines, and merges a heading with the block that follows it when the pair fits. A block longer than `target_words` is cut into overlapping word windows, as the Markdown and PDF chunkers do.

```python
from duckdb_vectors.chunkers.registry import resolve_chunker

chunker = resolve_chunker("text:target_words=200,overlap_words=20")
```

| Option | Default | Meaning |
| --- | --- | --- |
| `target_words` | 300 | Soft upper bound of a chunk, in words. |
| `overlap_words` | 0 | Words shared by two consecutive windows of a long block. |

The chunker claims `text/plain` and `text/csv`, plus the suffixes and filenames of the `indexing` section of the manifest: by default the code and configuration list of the [settings reference](settings-reference), MATLAB `.m` included, and the classic extensionless names `Dockerfile`, `Makefile`, `LICENSE` and `.gitignore`. HTML and XHTML are claimed by the HTML chunker below, XML by the XML chunker below, and JSON stays out because knowledge-base folders are full of JSON state files (the `.duckdb-vectors` cache among them); add `.json` to `indexing.text_extensions` to index it.

## HTML ingestion

The `html` chunker claims `.html`, `.htm` and `.xhtml` files by suffix, plus the `text/html` and `application/xhtml+xml` MIME types. It parses each page with BeautifulSoup's forgiving stdlib parser, never a strict XML parser, so XHTML and broken markup both go through. Boilerplate elements (`script`, `style`, `noscript`, `nav`, `footer`, `aside`, `iframe`, `svg`) and comments are removed, links keep their text and lose their target, images keep their alt text, and the content is converted to Markdown. The Markdown is then handed to the Markdown chunker, so `section_path`, the reserved `document.*` metadata and the chunk ids are the same as for a `.md` page. A page with no H1 takes its `<title>`, and a page with no heading at all takes its file name, as an H1, so its text is not lost. Files are read as bytes, so the parser honors the charset declared in the page.

```python
from duckdb_vectors.chunkers.registry import resolve_chunker

chunker = resolve_chunker("html:max_depth=5,drop_tags=nav+footer")
```

| Option | Default | Meaning |
| --- | --- | --- |
| `drop_tags` | `script,style,noscript,nav,footer,aside,iframe,svg` | Elements removed before the conversion; in a variant, separate them with `+`. |
| `max_depth` | 3 | Deepest heading level that opens its own section, forwarded to the Markdown chunker. |
| `overlap_words` | 0 | Words shared by two consecutive windows of a long section. |

The parser and the converter are core dependencies, like the PDF and office readers; when they cannot be imported the chunker claims nothing, so a mixed folder still indexes.

## XML ingestion

The `xml` chunker claims `.xml` files by suffix and streams them with the standard library's expat parser, never building a tree. It opens one chunk for each element whose local name is in `section_tags`, and emits it with the text of its own body: a section nested inside another is emitted on its own and its text is left out of the ancestor, so every word is indexed once. Text outside any section is emitted as text windows too, so the title or the abstract of a document is not lost.

Each section chunk carries `element_path` and `tag` in its metadata. `element_path` is the path from the root, such as `article/body/sec[2]`, where `[n]` is the 1-based position among same-named siblings, written only when greater than 1; `tag` is the local name of the element, such as `sec`. A document with no section element, and a document that does not parse, falls back to plain text windows, so a `pom.xml` stays searchable. Entity declarations are refused and external entities are never fetched.

```python
from duckdb_vectors.chunkers.registry import resolve_chunker

chunker = resolve_chunker("xml:section_tags=sec|chapter,max_depth=2")
```

| Option | Default | Meaning |
| --- | --- | --- |
| `section_tags` | `sec,section,chapter,div` | Element local names that open a chunk; in a variant, separate them with `\|`. |
| `max_depth` | 6 | Deepest section nesting kept as its own chunk; a deeper section folds into its nearest kept ancestor. |
| `target_words` | 300 | Soft upper bound of a chunk, in words. |
| `overlap_words` | 0 | Words shared by two consecutive windows of a long section. |

A collection that wants the raw XML markup indexed as text adds `.xml` back to `indexing.text_extensions`; the `text` chunker then claims the file again, because the composite tries its members in name order.

## Code ingestion

Code files are cut on their AST symbols: the `code` chunker claims the suffixes below and the composite tries it before the text chunker. A file whose language has no grammar stays on the `text` chunker, which claims the suffixes of `indexing.text_extensions` and cuts on blank lines and into word windows, without language awareness, so a function can span two chunks. `index_folder` also skips what the walk rules exclude: the paths of the repository's `.gitignore`, the shipped ignore list (vendored trees, lockfiles, minified bundles), secrets, files over `indexing.max_file_bytes` and binaries. The [settings reference](settings-reference) lists the keys.

The `code` chunker parses a file with tree-sitter, emits one chunk per function, method or class, keeps the largest symbol under `max_words` whole, splits a bigger one on its children, and windows a symbol that has no symbol children. Leading comments, attributes and annotations travel with the symbol that follows them, and the symbol path and node kind are recorded in the chunk metadata. Only suffixes whose grammar is installed are claimed, so a language without a grammar keeps the text chunker.

```python
from duckdb_vectors.chunkers.registry import resolve_chunker

chunker = resolve_chunker("code:max_words=200,overlap_words=20")
```

| Option | Default | Meaning |
| --- | --- | --- |
| `max_words` | 300 | Soft upper bound of a chunk, in words. |
| `overlap_words` | 0 | Words shared by two consecutive windows of an oversized symbol. |

The package ships the Python, C, C++, Fortran and Ada grammars; install another `tree-sitter-<language>` package and its suffixes are claimed too. On the #139 benchmark, AST chunking kept 94% of symbols whole against 70% on the Anthropic codebase set, and with the `potion` embedder it raised pass@10 there from 0.50 to 0.68.

| Language | Suffixes | Grammar package |
| --- | --- | --- |
| Python | `.py` | `tree-sitter-python` |
| Rust | `.rs` | `tree-sitter-rust` |
| Go | `.go` | `tree-sitter-go` |
| Java | `.java` | `tree-sitter-java` |
| Kotlin | `.kt` | `tree-sitter-kotlin` |
| Swift | `.swift` | `tree-sitter-swift` |
| Ruby | `.rb` | `tree-sitter-ruby` |
| TypeScript | `.ts` | `tree-sitter-typescript` |
| MATLAB | `.m` | `tree-sitter-matlab` |
| C | `.c`, `.h` | `tree-sitter-c` |
| C++ | `.cpp`, `.cc`, `.cxx`, `.hpp`, `.hh`, `.hxx`, `.ipp`, `.tpp`, `.inl` | `tree-sitter-cpp` |
| Fortran | `.f`, `.for`, `.f77`, `.f90`, `.f95`, `.f03`, `.f08` | `tree-sitter-fortran` |
| Ada | `.ada`, `.adb`, `.ads` | `tree-sitter-ada` |

`.h` is C: C++ headers usually use `.hpp`, `.hh` or `.hxx`. `.m` is MATLAB, and Objective-C only when its grammar replaces it. Without the grammar the file is still claimed as text by the `text` chunker, so it indexes and searches, with coarser chunks.

## Office ingestion

Word, Excel, PowerPoint and OpenDocument files are read in-process by native document libraries that ship with the package, like the PDF stack:

The composite claims `.docx`, `.xlsx`, `.pptx`, `.odt`, `.ods` and `.odp` by suffix. Each file is converted to Markdown and then cut by the Markdown chunker, so a Word heading chain, a sheet name or a slide number lands in `section_path` like any other section:

| Format | Section path | Indexed content |
| --- | --- | --- |
| `.docx` | Word heading chain | headings, lists, tables, document properties |
| `.xlsx` | `## <sheet name>` | one table per used range, merged cells expanded, cached value or formula |
| `.pptx` | `## Slide N: <title>` | text by outline level, tables, speaker notes under `### Notes` |
| `.odt` | ODF heading chain | headings, lists, tables |
| `.ods` | `## <sheet name>` | one table per sheet |
| `.odp` | `## Slide N: <title>` | slide text, tables, notes |

Document properties such as title, author, subject and creation date become chunk metadata through the same frontmatter path as a Markdown page.

The readers are imported lazily per file: if they cannot be imported, the chunker claims nothing instead of failing the walk, and requesting it directly raises an error naming the reinstall command. Legacy binary formats (`.doc`, `.xls`, `.ppt`), RTF and macro-enabled or template variants are not claimed; convert them first with the [transcode procedure](transcode-to-markdown-procedure). Pictures and diagrams are not read. Office files obey `indexing.max_file_bytes` like any other file, and an archive that would expand beyond a safety limit is reported as unreadable instead of exhausting memory.

## Mail ingestion

`.eml` files, Maildir folders, mbox archives and Outlook `.msg` files are read message by message: each message becomes its own document, with its envelope (sender, recipients, date, subject, message id) as filterable metadata such as `mail.from` or `mail.subject`. A message with both a plain-text and an HTML rendition is indexed once, from the plain text; an HTML-only body is converted to text. Attachments of supported types are indexed and attributed to their message under `mail.attachment.*`; the others are recorded there with `indexed: false`, never dropped. The `attachments` chunking option turns content indexing off, or restricts it to a `+`-separated MIME list, while keeping the names. PST and OST archives are not read: export them to mbox or `.eml` first.

## PDF ingestion

The `pdf` chunker reads a PDF one page at a time. The composite default already dispatches `.pdf` files to it, but you can force PDF-only indexing with the code-level `chunker=` override:

```python
from duckdb_vectors import PdfChunker, VectorStore, index_folder

store = VectorStore(db_path="vectors.duckdb")
report = index_folder(store, "pdfs", chunker=PdfChunker(), recursive=True)
```

Each chunk is page-scoped: `metadata["page"]` carries the 1-based page number and the chunk id is `{source}#p{N}:{pos}`, so re-indexing upserts in place even as pages shift. A page's text is split into the same overlapping word windows the markdown chunker uses, and one chunk is emitted per window.

A born-digital page carries an embedded text layer that is extracted directly. A scanned page has no usable text layer, so when a page's embedded text is shorter than the __min-chars threshold__ (default 16, tunable on the chunker) the page is rasterised and read with a local OCR engine. OCR runs __locally__ through `onnxruntime` — the same runtime `fastembed` already uses — so there is no cloud call on the indexing path. The models of RapidOCR ship inside its package, so OCR needs no download.

### Running headers and footers

Many PDFs repeat a header or a footer on every page: a document title, a chapter name, a notice, a page number. The `pdf` chunker drops these lines before it cuts the pages into windows, so they are not embedded, not matched by keyword search and not returned with every result.

A line is a candidate when it is among the first three or the last three lines of a page that carry text. Digits and spaces are ignored when lines are compared, so `Page 3 of 50` and `Page 4 of 50` are the same line. A candidate is dropped from every page where it sits at the edge when it is found on at least three pages and on at least half of the pages of the document, or half of its odd pages, or half of its even pages, for headers that alternate. A document of fewer than four pages is left as it is, and a line in the middle of a page is never dropped. The `duckdb_vectors.chunkers.pdf` logger names the lines dropped from each document, at the `INFO` level.

The `annotate` command reads the pages of a PDF as `index` does, so its topics, concepts and contexts follow the same setting. To keep the lines, use one of these; a flag wins over the variable, which wins over the manifest:

- the flag `--keep-repeated-lines` of `index` and `annotate`, and `--drop-repeated-lines` to drop them again for one run;
- the environment variable `DUCKDB_VECTORS_DROP_REPEATED_LINES=false`, which takes `true` or `false`;
- the `chunking` section of the [manifest](settings-reference):

```yaml
chunking:
  drop_repeated_lines: false
```

In code, pass `PdfChunker(drop_repeated_lines=False)`. Run `index` and `annotate` again after a change: the text of the pages changes.

### Another OCR engine

To use a different OCR engine, register your own chunker. For example, a Tesseract-backed variant through `pytesseract` is a drop-in alternative you can register yourself:

```python
from duckdb_vectors import register_chunker

register_chunker("pdf-tesseract", lambda variant: MyTesseractPdfChunker())
```

## See also

- [Tags reference](tags-reference): the reserved metadata keys that the chunkers add.
- [Embedders reference](embedders-reference): the other half of indexing.
