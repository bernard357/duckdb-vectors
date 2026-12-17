# Data Model: Office document ingestion

No persistent schema changes: office chunks are ordinary `Chunk` rows stored by
the existing `VectorStore`. The model below is the in-memory shape of the
feature.

## Entities

### Office document

One file claimed by `OfficeChunker`.

| Field | Type | Source | Notes |
| --- | --- | --- | --- |
| `path` | `Path` | the walk | relative source is set by `FilesystemChunker` |
| `suffix` | `str` | `path.suffix.lower()` | one of `.docx`, `.xlsx`, `.pptx`, `.odt`, `.ods`, `.odp` |
| `properties` | `dict[str, str]` | reader | `title`, `author`, `subject`, `created` when the format provides them |

Validation: the suffix must be one of the six; anything else is not claimed.
The file must be a readable zip container under `MAX_UNCOMPRESSED_BYTES`.

### Reader result

The only output of a reader: a Markdown document.

```text
---                       # optional YAML frontmatter from properties
title: Quarterly report
author: Martin Dupont
---
# Heading 1
## Sheet "Budget"
| Region | Q1 | Q2 |
...
```

### Section

A Markdown heading emitted by a reader; `MarkdownChunker` turns it into
`metadata["section_path"]`.

| Format | Heading convention | Section path example |
| --- | --- | --- |
| `.docx` | Word heading levels and outline levels | `introduction/background` |
| `.xlsx` | `## <sheet name>` per worksheet | `budget` |
| `.pptx` | `## Slide N: <title>` | `slide-3-quarterly-results` |
| `.odt` | ODF heading levels | `chapter-2/method` |
| `.ods` | `## <sheet name>` | `expenses` |
| `.odp` | `## Slide N: <title>` | `slide-1-introduction` |

A table larger than the word budget is split into row blocks with a
`### Rows N-M` sub-heading and a repeated header row.

### Chunk

Existing entity, unchanged.

| Field | Value for office chunks |
| --- | --- |
| `chunk_id` | `{source}:{position}` (Markdown chunker scheme) |
| `source` | folder-relative path, set by the walk |
| `position` | document order |
| `title` | nearest heading |
| `metadata.document.path` | source without suffix |
| `metadata.document.title` | frontmatter title, first heading, or file stem |
| `metadata.section_path` | heading slug chain |
| other metadata | frontmatter keys of the reader result |

## State

No state machine. `OfficeChunker` has two run-scoped resources: the cached
availability flag and the owned `MarkdownChunker` connection, both released in
`end_indexing`.

## Relationships

```text
folder ──walk──> Office document ──reader──> Markdown ──MarkdownChunker──> Chunk*
                       │                                                    │
                       └── properties ──frontmatter───────metadata──────────┘
```
