"""The ``bedrock`` generation engine: Amazon Bedrock Converse.

Needs the ``bedrock`` extra. The blocks are already Converse content blocks, so
a cache point after a long prefix maps straight onto a Bedrock cache point.
"""

import os
import threading
from typing import Any

from duckdb_vectors.generation.model import Usage

DEFAULT_REGION = "eu-central-1"


def default_region(attributes: dict[str, str] | None = None) -> str:
    """The region of an engine: the attribute, the ambient region, or a default."""
    return (
        (attributes or {}).get("region")
        or os.environ.get("AWS_REGION")
        or os.environ.get("AWS_DEFAULT_REGION")
        or DEFAULT_REGION
    )


class BedrockEngine:
    """Call a Bedrock model with the Converse API.

    ``client`` lets tests inject a stub; otherwise a ``bedrock-runtime`` client
    is built from ``session`` (or a session of the named ``profile``) and the
    region.
    """

    def __init__(
        self,
        model_id: str,
        attributes: dict[str, str] | None = None,
        session: Any = None,
        client: Any = None,
    ) -> None:
        self.model_id = model_id
        self.region = default_region(attributes)
        self.profile = (attributes or {}).get("profile")
        self.usage: Usage | None = None
        self._session = session
        self._client = client
        self._lock = threading.Lock()

    def _runtime(self) -> Any:
        if self._client is None:
            try:
                import boto3
                from botocore.config import Config
            except ImportError as exc:
                from duckdb_vectors.generation.engines import MissingSdkError

                raise MissingSdkError("bedrock", "bedrock", "boto3") from exc
            session = self._session or boto3.Session(profile_name=self.profile)
            self._client = session.client(
                "bedrock-runtime",
                region_name=self.region,
                config=Config(retries={"mode": "adaptive", "max_attempts": 10}),
            )
        return self._client

    def invoke(self, system: str, blocks: list[dict], max_tokens: int) -> str:
        """Answer one request with ``converse``, and count its tokens."""
        response = self._runtime().converse(
            modelId=self.model_id,
            system=[{"text": system}],
            messages=[{"role": "user", "content": blocks}],
            inferenceConfig={"maxTokens": max_tokens, "temperature": 0},
        )
        used = response.get("usage", {})
        if self.usage is not None:
            with self._lock:
                self.usage.input_tokens += used.get("inputTokens", 0)
                self.usage.output_tokens += used.get("outputTokens", 0)
                self.usage.cache_read_tokens += used.get("cacheReadInputTokens", 0)
                self.usage.cache_write_tokens += used.get("cacheWriteInputTokens", 0)
        return response["output"]["message"]["content"][0]["text"].strip()
