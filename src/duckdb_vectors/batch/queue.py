"""The queue of requests for Bedrock batch jobs, and the answers jobs brought back.

``directory/pending.jsonl`` holds the queued requests, ``directory/answers.jsonl``
the answers fetched from completed jobs, and ``directory/jobs.json`` the jobs.
A request is either a ``generation`` (a prompt for a model) or an ``embedding``
(a text for an embeddings model). A request already answered is served from the
answers; any other is queued and raises :class:`Deferred`, so a command run with a
queue first collects its requests, then, once jobs are fetched, completes from
the answers.
"""

import hashlib
import json
import threading
from pathlib import Path
from typing import Any


class Deferred(Exception):
    """A request queued for a batch job, with no answer yet."""


def request_key(model_id: str, system: str, blocks: list[dict], max_tokens: int) -> str:
    """The identity of a generation request, the same in the queue and answers."""
    texts = [block["text"] for block in blocks if "text" in block]
    payload = json.dumps([model_id, system, texts, max_tokens], ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def embedding_key(model_id: str, text: str) -> str:
    """The identity of an embedding request."""
    payload = json.dumps(["embedding", model_id, text], ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def _read_lines(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


class BatchQueue:
    """Requests for a batch job, the answers of earlier jobs, and those in flight.

    ``pending`` holds the requests that the current pass of a command asked for.

    ``inflight`` holds the keys that a submitted, unfinished job already holds:
    such a request is deferred without being queued again. With ``online`` set to
    a callable, a request that no job holds is answered at once instead of being
    deferred; the commands use it when too few requests are missing for a job.
    """

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.answers: dict[str, dict[str, Any]] = {}
        for record in _read_lines(directory / "answers.jsonl"):
            self.answers[record["key"]] = record
        self.pending: dict[str, dict] = {}
        self.inflight: set[str] = set()
        self.fresh: set[str] = set()
        self.online = False
        self.small = 0
        self.deferred = 0

    def answer(self, key: str) -> dict[str, Any] | None:
        """The stored answer record of ``key``, or ``None``."""
        return self.answers.get(key)

    def defer(self, record: dict) -> None:
        """Queue ``record`` unless a job holds it, and raise :class:`Deferred`."""
        key = record["key"]
        with self._lock:
            self.deferred += 1
            if key not in self.inflight:
                self.pending[key] = record
                self.fresh.add(key)
        raise Deferred(key)

    def ask(
        self,
        model_id: str,
        system: str,
        blocks: list[dict],
        max_tokens: int,
        region: str | None = None,
    ) -> str:
        """Return the answer of a generation request, or defer it."""
        key = request_key(model_id, system, blocks, max_tokens)
        if key in self.answers:
            return self.answers[key]["text"]
        self.defer(
            {
                "key": key,
                "kind": "generation",
                "model_id": model_id,
                "region": region,
                "system": system,
                "texts": [block["text"] for block in blocks if "text" in block],
                "max_tokens": max_tokens,
            }
        )
        raise AssertionError("unreachable")  # pragma: no cover

    def missing(self) -> int:
        """How many queued requests no submitted job holds yet."""
        return len(self.fresh)

    def reset_run(self) -> None:
        """Forget the counters of one pass, before running it again."""
        self.fresh = set()
        self.small = 0
        self.deferred = 0

    def save(self) -> int:
        """Write the queue; returns how many requests wait for a batch job."""
        with self._lock:
            lines = [json.dumps(r, ensure_ascii=False) for r in self.pending.values()]
            (self.directory / "pending.jsonl").write_text(
                "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8"
            )
            return len(lines)
