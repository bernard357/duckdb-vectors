"""Choose the engine of a generation model from the prefix of its spec."""

from typing import Any

from duckdb_vectors.generation.model import Engine, Usage
from duckdb_vectors.manifest import parse_model_spec


class MissingSdkError(ImportError):
    """The SDK of a provider is not installed; the message names the extra."""

    def __init__(self, provider: str, extra: str, package: str) -> None:
        super().__init__(
            f"The '{provider}' provider needs the {package} package. "
            f"Install it with: pip install 'duckdb-vectors[{extra}]'"
        )


def make_engine(
    spec: str,
    attributes: dict[str, str] | None = None,
    usage: Usage | None = None,
    session: Any = None,
) -> Engine:
    """Build the engine that the prefix of ``spec`` selects.

    ``attributes`` are the provider attributes of the manifest, without their
    prefix: ``region`` and ``profile`` for Bedrock, ``api_key`` and ``base_url``
    for Anthropic and OpenAI. Raises ``ValueError`` for an unknown provider and
    :class:`MissingSdkError` when the SDK is not installed.
    """
    provider, name = parse_model_spec(spec)
    attributes = attributes or {}
    if provider == "fake":
        from duckdb_vectors.generation.fake import FakeEngine

        engine: Engine = FakeEngine()
    elif provider == "bedrock":
        from duckdb_vectors.generation.bedrock import BedrockEngine

        engine = BedrockEngine(name, attributes, session=session)
    elif provider == "anthropic":
        from duckdb_vectors.generation.anthropic import AnthropicEngine

        engine = AnthropicEngine(name, attributes)
    elif provider == "openai":
        from duckdb_vectors.generation.openai import OpenAIEngine

        engine = OpenAIEngine(name, attributes)
    else:
        raise ValueError(
            f"Unknown generation provider '{provider}'. "
            "Use one of: bedrock, anthropic, openai, fake."
        )
    engine.usage = usage
    return engine
