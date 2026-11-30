"""Embeddings through the batch queue, with a cache by model and text.

``index`` embeds the texts of the chunks that changed. With a ``batch`` section
and a ``bedrock:`` embeddings model, :class:`BatchedEmbedder` serves each text
from the cache or from fetched answers, and defers the others as embedding
requests. The cache means that a re-run after a fetch embeds nothing.
"""

import hashlib
import json
import threading
from pathlib import Path

from duckdb_vectors.batch.queue import BatchQueue, Deferred, embedding_key
from duckdb_vectors.embedders.base import Embedder


class EmbeddingCache:
    """Vectors on disk, by model identifier and text, one JSONL file per model."""

    def __init__(self, directory: Path, model_identifier: str) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        name = hashlib.sha256(model_identifier.encode()).hexdigest()[:16]
        self.path = directory / f"{name}.jsonl"
        self._lock = threading.Lock()
        self._vectors: dict[str, list[float]] = {}
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    self._vectors[row["h"]] = row["v"]

    @staticmethod
    def _hash(text: str) -> str:
        return hashlib.sha256(text.encode()).hexdigest()

    def get(self, text: str) -> list[float] | None:
        """The cached vector of ``text``, or ``None``."""
        return self._vectors.get(self._hash(text))

    def put_many(self, items: dict[str, list[float]]) -> None:
        """Store vectors by text."""
        with self._lock, self.path.open("a", encoding="utf-8") as handle:
            for text, vector in items.items():
                key = self._hash(text)
                if key not in self._vectors:
                    self._vectors[key] = vector
                    handle.write(json.dumps({"h": key, "v": vector}) + "\n")


class BatchedEmbedder:
    """An embedder that answers from a cache and a batch queue.

    ``inner`` is the real embedder, used only when the queue is ``online`` for a
    request that no job holds. ``model_id`` and ``region`` identify the Bedrock
    model of the embedding jobs.
    """

    def __init__(
        self,
        inner: Embedder,
        queue: BatchQueue,
        cache: EmbeddingCache,
        model_id: str,
        region: str | None = None,
    ) -> None:
        self._inner = inner
        self._queue = queue
        self._cache = cache
        self._model_id = model_id
        self._region = region

    @property
    def model_identifier(self) -> str:
        """The identifier of the wrapped model, so etags do not change."""
        return self._inner.model_identifier

    @property
    def dimensions(self) -> int:
        """The dimensions of the wrapped model."""
        return self._inner.dimensions

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed ``texts``, deferring those that need a batch job."""
        vectors: dict[str, list[float]] = {}
        online: list[str] = []
        deferred = False
        for text in dict.fromkeys(texts):
            cached = self._cache.get(text)
            if cached is not None:
                vectors[text] = cached
                continue
            key = embedding_key(self._model_id, text)
            answer = self._queue.answer(key)
            if answer is not None and "embedding" in answer:
                vectors[text] = answer["embedding"]
                continue
            if self._queue.online and key not in self._queue.inflight:
                online.append(text)
                continue
            try:
                self._queue.defer(
                    {
                        "key": key,
                        "kind": "embedding",
                        "model_id": self._model_id,
                        "region": self._region,
                        "text": text,
                    }
                )
            except Deferred:
                deferred = True
        if online:
            vectors.update(zip(online, self._inner.embed(online), strict=True))
        self._cache.put_many({t: v for t, v in vectors.items()})
        if deferred:
            raise Deferred("embeddings")
        return [vectors[text] for text in texts]
