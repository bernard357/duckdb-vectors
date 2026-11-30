"""The ``openai`` generation engine: Chat Completions.

Needs the ``openai`` extra. With ``base_url`` it reaches any OpenAI-compatible
server: Azure OpenAI, OpenRouter, Mistral, Ollama, vLLM or LM Studio. Caching is
automatic on the provider side, so cache points are dropped.
"""

import threading
from typing import Any

from duckdb_vectors.generation.model import Usage


class OpenAIEngine:
    """Call a model with the Chat Completions API.

    ``attributes`` may hold ``api_key`` and ``base_url``; without a key the SDK
    reads ``OPENAI_API_KEY``. ``client`` lets tests inject a stub.
    """

    def __init__(
        self,
        model_id: str,
        attributes: dict[str, str] | None = None,
        client: Any = None,
    ) -> None:
        self.model_id = model_id
        self.attributes = attributes or {}
        self.usage: Usage | None = None
        self._client = client
        self._lock = threading.Lock()

    def _completions(self) -> Any:
        if self._client is None:
            try:
                import openai
            except ImportError as exc:
                from duckdb_vectors.generation.engines import MissingSdkError

                raise MissingSdkError("openai", "openai", "openai") from exc
            options: dict[str, Any] = {
                name: self.attributes[name]
                for name in ("api_key", "base_url")
                if self.attributes.get(name)
            }
            if "api_key" not in options and "base_url" in options:
                options["api_key"] = "not-needed"  # local servers ignore the key
            self._client = openai.OpenAI(**options)
        return self._client

    def invoke(self, system: str, blocks: list[dict], max_tokens: int) -> str:
        """Answer one request, and count its tokens."""
        text = "".join(block["text"] for block in blocks if "text" in block)
        response = self._completions().chat.completions.create(
            model=self.model_id,
            max_tokens=max_tokens,
            temperature=0,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": text},
            ],
        )
        used = getattr(response, "usage", None)
        if used is not None and self.usage is not None:
            details = getattr(used, "prompt_tokens_details", None)
            cached = getattr(details, "cached_tokens", 0) or 0
            with self._lock:
                self.usage.input_tokens += (used.prompt_tokens or 0) - cached
                self.usage.cache_read_tokens += cached
                self.usage.output_tokens += used.completion_tokens or 0
        return (response.choices[0].message.content or "").strip()
