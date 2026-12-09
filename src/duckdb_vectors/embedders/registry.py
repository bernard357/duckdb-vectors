"""Resolve an embeddings string to an :class:`Embedder` instance.

An embeddings string is either a bare name (``"local"``, ``"hashing"``) or a
``prefix:model`` pair (``"local:BAAI/bge-small-en-v1.5"``,
``"huggingface:Qwen/Qwen3-Embedding-0.6B"``, ``"bedrock:titan"``). Factories are
registered by prefix; the model (the part after the first colon) is passed
through to the factory. The former prefixes ``fastembed`` and ``hf`` stay
registered as aliases of ``local`` and ``huggingface``.

A manifest names the attributes of a provider, such as ``bedrock_region``. They
reach a factory that declares an ``attributes`` parameter, without their prefix.
The local factories also read ``models_folder`` and ``offline`` from them, else
from the environment (see :class:`ModelLocation`).

Contributors add open or closed, local or cloud backends by calling
:func:`register_embedder` with a factory, keeping the core free of heavy
dependencies.
"""

import inspect
from collections.abc import Callable, Mapping

from duckdb_vectors.embedders.base import Embedder, ModelLocation
from duckdb_vectors.embedders.hashing import HashingEmbedder

EmbedderFactory = Callable[[str | None], Embedder]

_REGISTRY: dict[str, EmbedderFactory] = {}


def register_embedder(name: str, factory: EmbedderFactory) -> None:
    """Register a backend factory under ``name``.

    The factory receives the variant string (the part after the first colon in
    the backend spec) or ``None`` when no variant is given.
    """
    _REGISTRY[name] = factory


LEGACY_PREFIXES = {"fastembed": "local", "hf": "huggingface"}


def canonical_embeddings(spec: str) -> str:
    """Return ``spec`` with its deprecated prefix replaced by the current one.

    ``fastembed:<model>`` becomes ``local:<model>`` and ``hf:<repo>`` becomes
    ``huggingface:<repo>``; any other spec is returned as it is. Both spellings
    resolve to the same embedder and record the same model identifier.
    """
    name, colon, rest = spec.partition(":")
    return f"{LEGACY_PREFIXES.get(name, name)}{colon}{rest}"


def _accepts_attributes(factory: EmbedderFactory) -> bool:
    try:
        parameters = inspect.signature(factory).parameters
    except (TypeError, ValueError):
        return False
    return "attributes" in parameters


def resolve_embedder(
    spec: str, attributes: Mapping[str, str] | None = None
) -> Embedder:
    """Resolve an embeddings string such as ``"local"`` or ``"bedrock:titan"``.

    ``attributes`` are the provider attributes of a manifest, without their
    prefix. Raises ``ValueError`` for an unknown prefix, listing the registered
    prefixes to aid discovery.
    """
    name, _, variant = spec.partition(":")
    factory = _REGISTRY.get(name)
    if factory is None:
        known = ", ".join(sorted(_REGISTRY)) or "(none)"
        raise ValueError(
            f"Unknown embedding backend '{name}'. Registered backends: {known}."
        )
    if attributes and _accepts_attributes(factory):
        return factory(variant or None, attributes=dict(attributes))  # type: ignore[call-arg]
    return factory(variant or None)


def _hashing_factory(variant: str | None) -> Embedder:
    if variant:
        return HashingEmbedder(dimensions=int(variant))
    return HashingEmbedder()


def _fastembed_factory(
    variant: str | None, attributes: Mapping[str, str] | None = None
) -> Embedder:
    from duckdb_vectors.embedders.fastembed import FastembedEmbedder

    location = ModelLocation.resolve(attributes)
    return FastembedEmbedder(
        model_name=variant or None,
        cache_dir=location.folder,
        local_files_only=location.offline,
    )


def _local_factory(
    variant: str | None, attributes: Mapping[str, str] | None = None
) -> Embedder:
    """``local:<model>`` runs fastembed; ``local:hashing`` is the test embedder."""
    if variant and variant.partition(":")[0] == "hashing":
        return _hashing_factory(variant.partition(":")[2] or None)
    return _fastembed_factory(variant, attributes)


def _hf_factory(
    variant: str | None, attributes: Mapping[str, str] | None = None
) -> Embedder:
    from duckdb_vectors.embedders.huggingface import HuggingFaceEmbedder

    if not variant:
        raise ValueError(
            "The 'huggingface' prefix requires a repository id, e.g. "
            "'huggingface:Qwen/Qwen3-Embedding-0.6B'."
        )
    location = ModelLocation.resolve(attributes)
    return HuggingFaceEmbedder(
        repo_id=variant,
        token=(attributes or {}).get("token"),
        cache_dir=location.folder,
        local_files_only=location.offline,
    )


def _bedrock_factory(
    variant: str | None, attributes: Mapping[str, str] | None = None
) -> Embedder:
    from duckdb_vectors.embedders.bedrock import BedrockEmbedder

    attributes = attributes or {}
    session = None
    if attributes.get("profile"):
        try:
            import boto3
        except ImportError as exc:  # pragma: no cover - import guard
            raise ImportError(
                "The 'bedrock' backend requires boto3. Install it with "
                "'pip install duckdb-vectors[bedrock]'."
            ) from exc
        session = boto3.Session(profile_name=attributes["profile"])
    return BedrockEmbedder(
        model=variant or "titan", session=session, region_name=attributes.get("region")
    )


register_embedder("hashing", _hashing_factory)
register_embedder("local", _local_factory)
register_embedder("fastembed", _fastembed_factory)
register_embedder("huggingface", _hf_factory)
register_embedder("hf", _hf_factory)
register_embedder("bedrock", _bedrock_factory)
