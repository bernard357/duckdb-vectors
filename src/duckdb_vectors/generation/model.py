"""A language model behind one call, with usage accounting and an answer cache.

The generation commands call a model once, upstream of search: never at chunking
or indexing time. A :class:`Model` wraps an engine (``bedrock``, ``anthropic``,
``openai`` or ``fake``), counts calls and tokens in one shape whatever the
engine, and, with a batch queue, serves answered requests from it and defers the
others for a batch job.
"""

import hashlib
import json
import threading
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel

from duckdb_vectors.batch.queue import BatchQueue, request_key

# USD per million tokens: input, output, cache write, cache read. A cost is
# reported only for the models listed here; check the price list before relying
# on it. The key is a substring of the model identifier.
PRICES: dict[str, dict[str, float]] = {
    "claude-haiku-4-5": {
        "input": 1.0,
        "output": 5.0,
        "cache_write": 1.25,
        "cache_read": 0.10,
    },
}


class Engine(Protocol):
    """One engine per SDK: ``invoke(system, blocks, max_tokens) -> text``.

    ``blocks`` are Converse content blocks: ``{"text": ...}`` and, after a long
    prefix, ``{"cachePoint": {"type": "default"}}``. An engine maps them to the
    caching of its provider, and adds the tokens it used to ``usage``.
    """

    usage: "Usage | None"

    def invoke(self, system: str, blocks: list[dict], max_tokens: int) -> str:
        """Answer one request."""
        ...


class Usage(BaseModel):
    """Model calls and tokens of a run, and answers served from the cache."""

    calls: int = 0
    cached_answers: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0

    def usd(self, model_id: str = "") -> float | None:
        """Estimated cost in USD, or ``None`` when the model has no known price."""
        for name, prices in PRICES.items():
            if name in model_id:
                return (
                    self.input_tokens * prices["input"]
                    + self.output_tokens * prices["output"]
                    + self.cache_write_tokens * prices["cache_write"]
                    + self.cache_read_tokens * prices["cache_read"]
                ) / 1_000_000
        return None

    def report(self, model_id: str = "") -> dict:
        """The counters, with ``usd_estimate`` when the price is known."""
        report = self.model_dump()
        cost = self.usd(model_id)
        if cost is not None:
            report["usd_estimate"] = round(cost, 4)
        return report


class Model:
    """A language model with usage accounting, behind :class:`Engine`.

    ``spec`` is a ``provider:model`` string. ``engine`` defaults to the one that
    the provider prefix selects, built on first use; tests pass their own. With
    ``batch``, requests go to a :class:`BatchQueue` instead: answered ones are
    returned, others raise :class:`~duckdb_vectors.batch.queue.Deferred`.
    Thread safe.
    """

    def __init__(
        self,
        spec: str = "fake",
        engine: Engine | None = None,
        batch: BatchQueue | None = None,
        attributes: dict[str, str] | None = None,
        session: Any = None,
    ) -> None:
        from duckdb_vectors.manifest import parse_model_spec

        self.spec = spec
        provider, name = parse_model_spec(spec)
        self.provider = provider
        self.model_id = name or provider
        self.region = (attributes or {}).get("region")
        self.usage = Usage()
        self.batch = batch
        self._attributes = attributes or {}
        self._session = session
        self._engine = engine
        self._lock = threading.Lock()
        if engine is not None and getattr(engine, "usage", None) is None:
            engine.usage = self.usage

    @property
    def engine(self) -> Engine:
        """The engine of this model, built on first use."""
        with self._lock:
            if self._engine is None:
                from duckdb_vectors.generation.engines import make_engine

                self._engine = make_engine(
                    self.spec, self._attributes, self.usage, self._session
                )
            return self._engine

    def __call__(self, system: str, blocks: list[dict], max_tokens: int = 600) -> str:
        with self._lock:
            self.usage.calls += 1
        if self.batch is not None:
            key = request_key(self.model_id, system, blocks, max_tokens)
            answer = self.batch.answer(key)
            if answer is not None:
                return answer["text"]
            if not self.batch.online or key in self.batch.inflight:
                return self.batch.ask(
                    self.model_id, system, blocks, max_tokens, self.region
                )
        return self.engine.invoke(system, blocks, max_tokens)

    def text(self, system: str, user: str, max_tokens: int = 600) -> str:
        """Call with a single text block."""
        return self(system, [{"text": user}], max_tokens)

    def report(self) -> dict:
        """The usage of this model, with the cost when its price is known."""
        return self.usage.report(self.model_id)


class AnswerCache:
    """Answers stored on disk under the hash of everything that produced them."""

    def __init__(self, directory: Path, usage: Usage | None = None) -> None:
        self.directory = directory
        self.usage = usage
        directory.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def key(*parts: object) -> str:
        """The cache key of ``parts``."""
        return hashlib.sha256("\x1f".join(map(str, parts)).encode()).hexdigest()

    def get(self, key: str) -> Any:
        """The cached answer, or ``None``."""
        entry = self.directory / f"{key}.json"
        if not entry.exists():
            return None
        if self.usage is not None:
            self.usage.cached_answers += 1
        return json.loads(entry.read_text(encoding="utf-8"))

    def put(self, key: str, value: Any) -> Any:
        """Store ``value`` under ``key`` and return it."""
        (self.directory / f"{key}.json").write_text(
            json.dumps(value, ensure_ascii=False), encoding="utf-8"
        )
        return value
