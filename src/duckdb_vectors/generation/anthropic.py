"""The ``anthropic`` generation engine: the Anthropic Messages API.

Needs the ``anthropic`` extra. A cache point after a long prefix becomes a
``cache_control`` marker on the block before it.
"""

import threading
from typing import Any

from duckdb_vectors.generation.model import Usage


def to_messages_content(blocks: list[dict]) -> list[dict]:
    """Map Converse blocks to Messages API content, with cache markers."""
    content: list[dict] = []
    for block in blocks:
        if "cachePoint" in block:
            if content:
                content[-1]["cache_control"] = {"type": "ephemeral"}
            continue
        content.append({"type": "text", "text": block["text"]})
    return content


class AnthropicEngine:
    """Call a Claude model with the Messages API.

    ``attributes`` may hold ``api_key`` and ``base_url``; without a key the SDK
    reads ``ANTHROPIC_API_KEY``. ``client`` lets tests inject a stub.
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

    def _messages(self) -> Any:
        if self._client is None:
            try:
                import anthropic
            except ImportError as exc:
                from duckdb_vectors.generation.engines import MissingSdkError

                raise MissingSdkError("anthropic", "anthropic", "anthropic") from exc
            options: dict[str, Any] = {
                name: self.attributes[name]
                for name in ("api_key", "base_url")
                if self.attributes.get(name)
            }
            self._client = anthropic.Anthropic(**options)
        return self._client

    def invoke(self, system: str, blocks: list[dict], max_tokens: int) -> str:
        """Answer one request, and count its tokens."""
        response = self._messages().messages.create(
            model=self.model_id,
            max_tokens=max_tokens,
            temperature=0,
            system=[{"type": "text", "text": system}],
            messages=[{"role": "user", "content": to_messages_content(blocks)}],
        )
        used = response.usage
        if self.usage is not None:
            with self._lock:
                self.usage.input_tokens += getattr(used, "input_tokens", 0) or 0
                self.usage.output_tokens += getattr(used, "output_tokens", 0) or 0
                self.usage.cache_write_tokens += (
                    getattr(used, "cache_creation_input_tokens", 0) or 0
                )
                self.usage.cache_read_tokens += (
                    getattr(used, "cache_read_input_tokens", 0) or 0
                )
        return "".join(
            part.text for part in response.content if getattr(part, "text", None)
        ).strip()
