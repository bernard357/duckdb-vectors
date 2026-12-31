"""duckdb-vectors: an embeddable semantic-search building block.

Exposes a simplified, S3-Vectors-flavored interface over a local DuckDB
database with hybrid vector + BM25 retrieval. One DuckDB file is one index.
"""

import os

# ONNX Runtime, which runs the local models, sends usage data to Microsoft unless
# this variable is set before it loads. A value set by the user is kept.
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")

from duckdb_vectors.catalog import CatalogError
from duckdb_vectors.chunkers.base import Chunker
from duckdb_vectors.chunkers.composite import CompositeChunker
from duckdb_vectors.chunkers.markdown import MarkdownChunker
from duckdb_vectors.chunkers.pdf import PdfChunker
from duckdb_vectors.chunkers.registry import register_chunker, resolve_chunker
from duckdb_vectors.chunkers.text import TextChunker
from duckdb_vectors.config import Settings
from duckdb_vectors.corpus_profile import CorpusProfile, profile_corpus
from duckdb_vectors.drafts import (
    ClusterDeletion,
    ClusterDescription,
    ClusterDraft,
    ClusterDrafts,
    cluster_chunks,
    describe_clusters,
)
from duckdb_vectors.edits import LabelError
from duckdb_vectors.embedders.base import Embedder
from duckdb_vectors.embedders.registry import register_embedder, resolve_embedder
from duckdb_vectors.etag import compute_etag
from duckdb_vectors.filters import FilterError
from duckdb_vectors.formatting import format_context
from duckdb_vectors.indexer import (
    EmptyFolderError,
    IndexReport,
    index_folder,
)
from duckdb_vectors.indexing import SkippedFile
from duckdb_vectors.labelling import (
    LabelAssignment,
    VocabularyUpdate,
    assign_labels,
    update_vocabulary,
)
from duckdb_vectors.mcp_server import build_server
from duckdb_vectors.memory import Correction, Memory, MemoryRefusedError
from duckdb_vectors.models import Chunk, SearchResult
from duckdb_vectors.notes import NewNote, Note, NoteLinks
from duckdb_vectors.provenance import EmbeddingMismatchError
from duckdb_vectors.schema import NewerSchemaError
from duckdb_vectors.store import (
    DatabaseLockedError,
    ReadOnlyDatabaseError,
    VectorStore,
)
from duckdb_vectors.vocabulary import Change

__all__ = [
    "CatalogError",
    "Change",
    "Chunk",
    "Chunker",
    "ClusterDeletion",
    "ClusterDescription",
    "ClusterDraft",
    "ClusterDrafts",
    "CompositeChunker",
    "CorpusProfile",
    "Correction",
    "DatabaseLockedError",
    "Embedder",
    "EmbeddingMismatchError",
    "EmptyFolderError",
    "FilterError",
    "IndexReport",
    "LabelAssignment",
    "LabelError",
    "MarkdownChunker",
    "Memory",
    "MemoryRefusedError",
    "NewNote",
    "NewerSchemaError",
    "Note",
    "NoteLinks",
    "PdfChunker",
    "ReadOnlyDatabaseError",
    "SearchResult",
    "Settings",
    "SkippedFile",
    "TextChunker",
    "VectorStore",
    "VocabularyUpdate",
    "assign_labels",
    "build_server",
    "cluster_chunks",
    "compute_etag",
    "describe_clusters",
    "format_context",
    "index_folder",
    "profile_corpus",
    "register_chunker",
    "register_embedder",
    "resolve_chunker",
    "resolve_embedder",
    "update_vocabulary",
]
