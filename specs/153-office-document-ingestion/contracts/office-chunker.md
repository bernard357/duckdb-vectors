# Contract: OfficeChunker

Public surface of the office chunker, as a user or a contributor sees it.

## Chunker spec

```python
from duckdb_vectors.chunkers.registry import resolve_chunker

chunker = resolve_chunker("office")                       # defaults
chunker = resolve_chunker("office:max_depth=5,overlap_words=20")
```

| Option | Default | Meaning |
| --- | --- | --- |
| `max_depth` | 3 | deepest heading level that opens a section |
| `overlap_words` | 0 | words shared by two consecutive windows |

Options are declared in the registry, so `composite:max_depth=5` reaches both
the markdown and the office chunker.

## Claims

| Suffix | Claimed when |
| --- | --- |
| `.docx`, `.xlsx`, `.pptx`, `.odt`, `.ods`, `.odp` | the office backend is importable |

- Matching is by lowercase suffix, never by MIME type.
- `handles` returns False for every office suffix when the backend is missing,
  so a default install ignores office files exactly as it does today.
- `handles` never imports the backend (availability is probed with
  `importlib.util.find_spec`).

## Behaviour

- `chunk_file(path)` yields `Chunk`s in document order, ids
  `{source}:{position}`, each with `section_path` set by the Markdown chunker.
- Each format maps to a Markdown document: heading chain, sheet names, slide
  number and title, tables, speaker notes.
- Document properties become YAML frontmatter and therefore chunk metadata.
- Re-indexing the same file yields the same ids and text.

## Errors

| Situation | Behaviour |
| --- | --- |
| Backend missing, composite walk | file not claimed, no error |
| Backend missing, `chunk_file` called directly | `ImportError` naming `pip install "duckdb-vectors[office]"` |
| Corrupt or encrypted file | the file is reported and skipped as unreadable |
| File over `indexing.max_file_bytes` | skipped by the walk as too large |
| Archive over `MAX_UNCOMPRESSED_BYTES` | reported and skipped as unreadable |
| Empty document | zero chunks, counted as a file |

## Composite integration

`OfficeChunker` is a `FilesystemChunker` member of the composite. It forwards
`configure`, `begin_indexing` and `end_indexing` to its owned
`MarkdownChunker`, and no other chunker's claim changes.
