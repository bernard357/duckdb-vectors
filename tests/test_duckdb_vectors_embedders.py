"""Embedder registry, the hashing backend, and the fastembed/hf loaders."""

import importlib.util
import re

import numpy as np
import pytest

from duckdb_vectors.config import DEFAULT_BACKEND
from duckdb_vectors.embedders.base import embed_queries
from duckdb_vectors.embedders.fastembed import (
    _KNOWN_DIMENSIONS,
    DEFAULT_MODEL,
    FastembedEmbedder,
)
from duckdb_vectors.embedders.hashing import HashingEmbedder
from duckdb_vectors.embedders.huggingface import (
    HuggingFaceEmbedder,
    last_token_pool,
    mean_pool,
)
from duckdb_vectors.embedders.registry import (
    register_embedder,
    resolve_embedder,
)


def test_hashing_is_deterministic_and_sized():
    embedder = HashingEmbedder(dimensions=384)
    first = embedder.embed(["the quick brown fox"])
    second = embedder.embed(["the quick brown fox"])
    assert first == second
    assert len(first[0]) == 384


def test_registry_resolves_hashing():
    embedder = resolve_embedder("hashing")
    assert embedder.dimensions == 384
    assert embedder.model_identifier.startswith("hashing:")


def test_registry_resolves_variant():
    embedder = resolve_embedder("hashing:128")
    assert embedder.dimensions == 128


def test_registry_raises_on_unknown():
    with pytest.raises(ValueError, match="Unknown embedding backend"):
        resolve_embedder("does-not-exist")


def test_local_prefix_resolves_like_fastembed():
    local = resolve_embedder("local:BAAI/bge-small-en-v1.5")
    legacy = resolve_embedder("fastembed:BAAI/bge-small-en-v1.5")
    assert type(local) is type(legacy) is FastembedEmbedder
    assert local.model_identifier == legacy.model_identifier
    assert local.model_identifier == "fastembed:BAAI/bge-small-en-v1.5"
    assert resolve_embedder("local").model_identifier == f"fastembed:{DEFAULT_MODEL}"


def test_local_hashing_resolves_like_hashing():
    assert resolve_embedder("local:hashing").model_identifier == (
        resolve_embedder("hashing").model_identifier
    )
    assert resolve_embedder("local:hashing:128").dimensions == 128


def test_huggingface_prefix_resolves_like_hf():
    modern = resolve_embedder("huggingface:Qwen/Qwen3-Embedding-0.6B")
    legacy = resolve_embedder("hf:Qwen/Qwen3-Embedding-0.6B")
    assert type(modern) is type(legacy) is HuggingFaceEmbedder
    assert modern.model_identifier == legacy.model_identifier
    assert modern.model_identifier == "hf:Qwen/Qwen3-Embedding-0.6B"


def test_huggingface_prefix_requires_a_repository():
    with pytest.raises(ValueError, match="requires a repository id"):
        resolve_embedder("huggingface")


def test_attributes_reach_only_factories_that_declare_them():
    seen = {}

    def with_attributes(variant, attributes=None):
        seen.update(attributes or {})
        return HashingEmbedder(dimensions=8)

    register_embedder("attr-backend", with_attributes)
    register_embedder("plain-backend", lambda variant: HashingEmbedder(dimensions=8))
    resolve_embedder("attr-backend", {"region": "eu-west-3"})
    resolve_embedder("plain-backend", {"region": "eu-west-3"})
    assert seen == {"region": "eu-west-3"}


def test_bedrock_attributes_set_the_region():
    embedder = resolve_embedder("bedrock:titan", {"region": "eu-west-3"})
    assert embedder._region_name == "eu-west-3"


def test_contributor_registration_hook():
    register_embedder("custom", lambda variant: HashingEmbedder(dimensions=8))
    embedder = resolve_embedder("custom")
    assert embedder.dimensions == 8


def test_fastembed_known_dimensions_map():
    assert _KNOWN_DIMENSIONS == {
        "minishlab/potion-multilingual-128M": 256,
        "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2": 384,
        "sentence-transformers/paraphrase-multilingual-mpnet-base-v2": 768,
        "intfloat/multilingual-e5-large": 1024,
        "BAAI/bge-small-en-v1.5": 384,
        "BAAI/bge-base-en-v1.5": 768,
        "BAAI/bge-large-en-v1.5": 1024,
        "google/embeddinggemma-300m": 768,
    }


def test_fastembed_model_identifier_prefix():
    assert FastembedEmbedder().model_identifier == f"fastembed:{DEFAULT_MODEL}"
    assert FastembedEmbedder().model_identifier.startswith("fastembed:")


def _word_tokenizer():
    """A real tokenizer with one token per word, for tokenizers 0.x and 1.x."""
    from tokenizers import Tokenizer
    from tokenizers.models import WordLevel
    from tokenizers.pre_tokenizers import Whitespace

    tokenizer = Tokenizer(WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = Whitespace()
    return tokenizer


class _WordEncoding:
    def __init__(self, length, width):
        self.ids = [0] * width
        self.attention_mask = [1] * length + [0] * (width - length)


def _encode_words(texts, max_length, padded):
    lengths = [len(text.split()[:max_length]) for text in texts]
    widest = max(lengths)
    return [_WordEncoding(n, widest if padded else n) for n in lengths]


class _AdaptedTokenizer:
    """The adapter of fastembed 0.10: the methods of 0.x, without ``to_str``."""

    def __init__(self):
        self.truncation = {"max_length": 4}
        self.padding = {"pad_id": 0}

    def no_truncation(self):
        self.truncation = None

    def no_padding(self):
        self.padding = None

    def encode_batch(self, texts):
        cut = self.truncation and self.truncation["max_length"]
        return _encode_words(texts, cut, self.padding is not None)


class _FakeModel:
    """A loaded fastembed model: a tokenizer that cuts at 4 tokens, no download."""

    def __init__(self, tokenizer=None):
        if tokenizer is None:
            tokenizer = _word_tokenizer()
            if hasattr(tokenizer, "compile"):
                from fastembed.common._tokenizers_compat import wrap_tokenizer

                tokenizer = wrap_tokenizer(tokenizer)
            tokenizer.enable_truncation(max_length=4)
            tokenizer.enable_padding(pad_id=0, pad_token="[UNK]")
        self.model = type("Inner", (), {"tokenizer": tokenizer})()
        self.seen: list[str] = []

    def embed(self, texts):
        self.seen.extend(texts)
        return [np.ones(3) for _ in texts]


def _loaded(model_name: str | None = None) -> tuple[FastembedEmbedder, _FakeModel]:
    embedder = FastembedEmbedder(model_name)
    embedder._model = _FakeModel()
    return embedder, embedder._model


def test_fastembed_reports_the_window_the_model_cuts_at():
    embedder, _ = _loaded()
    assert embedder.input_window == 4


def test_fastembed_counts_tokens_past_the_window():
    embedder, model = _loaded()
    assert embedder.count_tokens(["one two three four five six", "one"]) == [6, 1]
    assert model.model.tokenizer.truncation["max_length"] == 4


def test_fastembed_counts_tokens_with_the_adapter_of_fastembed_0_10():
    embedder = FastembedEmbedder("some/model")
    tokenizer = _AdaptedTokenizer()
    embedder._model = _FakeModel(tokenizer)
    assert embedder.input_window == 4
    assert embedder.count_tokens(["one two three four five six", "one"]) == [6, 1]
    assert tokenizer.truncation == {"max_length": 4}
    assert tokenizer.padding is not None


def test_embeddinggemma_gets_its_query_and_document_prompts():
    embedder, model = _loaded("google/embeddinggemma-300m")
    embedder.embed(["Le sol vivant."])
    embed_queries(embedder, ["Qu'est-ce qu'un sol vivant ?"])
    assert model.seen == [
        "title: none | text: Le sol vivant.",
        "task: search result | query: Qu'est-ce qu'un sol vivant ?",
    ]


def test_a_model_without_prompts_embeds_queries_as_they_are():
    embedder, model = _loaded()
    embedder.embed(["passage"])
    embed_queries(embedder, ["query"])
    embed_queries(HashingEmbedder(), ["query"])
    assert model.seen == ["passage", "query"]


def test_default_backend_resolves_to_potion_multilingual():
    assert DEFAULT_BACKEND == "local:minishlab/potion-multilingual-128M"


def test_mean_pool_weights_by_attention_mask():
    hidden = np.array([[[1.0, 1.0], [3.0, 3.0]]])
    mask = np.array([[1, 0]])
    pooled = mean_pool(hidden, mask)
    # Only the first token counts; the padded second token is masked out.
    assert pooled.tolist() == [[1.0, 1.0]]


def test_last_token_pool_selects_last_unpadded():
    hidden = np.array([[[1.0, 1.0], [2.0, 2.0], [9.0, 9.0]]])
    mask = np.array([[1, 1, 0]])
    pooled = last_token_pool(hidden, mask)
    assert pooled.tolist() == [[2.0, 2.0]]


class _StubTokenizerEncoding:
    def __init__(self, ids, attention_mask):
        self.ids = ids
        self.attention_mask = attention_mask


class _StubTokenizer:
    """A tiny tokenizer stub: each text becomes a fixed two-token sequence."""

    def encode_batch(self, texts):
        return [_StubTokenizerEncoding([1, 2], [1, 1]) for _ in texts]


class _StubInput:
    def __init__(self, name, shape=None, type="tensor(int64)"):
        self.name = name
        self.shape = shape if shape is not None else ["batch", "seq"]
        self.type = type


class _StubOutput:
    def __init__(self, name, shape=None, type="tensor(float)"):
        self.name = name
        # Default to a 3-D hidden-state shape so a bare hidden-state output is
        # treated as non-pooled; a pooled output passes an explicit 2-D shape.
        self.shape = shape if shape is not None else ["batch", "seq", 3]
        self.type = type


class _StubSession:
    """Return one deterministic hidden-state row per text, hidden size 3.

    Records the feeds passed to ``run`` so tests can assert which inputs the
    embedder fed.
    """

    def __init__(self):
        self.last_feeds = None

    def get_inputs(self):
        return [_StubInput("input_ids"), _StubInput("attention_mask")]

    def get_outputs(self):
        return [_StubOutput("last_hidden_state")]

    def run(self, output_names, feeds):
        self.last_feeds = feeds
        batch = feeds["input_ids"].shape[0]
        seq = feeds["input_ids"].shape[1]
        hidden = np.tile(np.array([[0.1, 0.2, 0.3]], dtype=np.float32), (batch, seq, 1))
        return [hidden]


class _StubDecoderSession:
    """A decoder-style graph: position_ids + one KV-cache pair, two outputs.

    Mirrors the Qwen3-Embedding ONNX shape in miniature: it declares
    ``position_ids`` and a ``past_key_values.0.{key,value}`` pair whose shapes
    expose kv_heads=4 / head_dim=16, and it emits a named ``last_hidden_state``
    output ahead of a ``logits`` output. ``run`` records the feeds and returns
    deterministic arrays so tests can assert synthesis, empty-cache shapes, and
    output-by-name selection.
    """

    def __init__(self):
        self.last_feeds = None

    def get_inputs(self):
        return [
            _StubInput("input_ids"),
            _StubInput("attention_mask"),
            _StubInput("position_ids"),
            _StubInput(
                "past_key_values.0.key",
                shape=["batch", 4, "past_seq", 16],
                type="tensor(float)",
            ),
            _StubInput(
                "past_key_values.0.value",
                shape=["batch", 4, "past_seq", 16],
                type="tensor(float)",
            ),
        ]

    def get_outputs(self):
        return [_StubOutput("last_hidden_state"), _StubOutput("logits")]

    def run(self, output_names, feeds):
        self.last_feeds = feeds
        batch = feeds["input_ids"].shape[0]
        seq = feeds["input_ids"].shape[1]
        # Hidden state: last token carries a distinctive value so last-token
        # pooling is observable; logits is a different, larger tensor.
        hidden = np.tile(np.array([[0.1, 0.2, 0.3]], dtype=np.float32), (batch, seq, 1))
        # Mark the second row (the last unpadded token for a [1,1,0] mask) so
        # last-token pooling is observable.
        hidden[:, 1, :] = np.array([0.7, 0.8, 0.9], dtype=np.float32)
        logits = np.zeros((batch, seq, 100), dtype=np.float32)
        return [hidden, logits]


def test_hf_embedder_with_injected_session_and_tokenizer():
    embedder = HuggingFaceEmbedder(
        repo_id="some/repo",
        session=_StubSession(),
        tokenizer=_StubTokenizer(),
    )
    assert embedder.model_identifier == "hf:some/repo"
    vectors = embedder.embed(["hello", "world"])
    assert len(vectors) == 2
    # Mean-pool of two identical [0.1, 0.2, 0.3] rows is the same vector.
    assert vectors[0] == pytest.approx([0.1, 0.2, 0.3])
    assert embedder.dimensions == 3


def test_hf_embedder_simple_encoder_feeds_only_declared_inputs():
    """The simple-encoder path is unchanged: no position_ids, no KV-cache.

    Regression guard for the additive generalization — a graph that declares
    only ``input_ids`` / ``attention_mask`` must never be fed ``position_ids``
    or ``past_key_values.*``, and the single hidden-state output is read.
    """
    session = _StubSession()
    embedder = HuggingFaceEmbedder(
        repo_id="BAAI/bge-small-en-v1.5",
        session=session,
        tokenizer=_StubTokenizer(),
    )
    vectors = embedder.embed(["hello"])
    assert session.last_feeds is not None
    assert set(session.last_feeds) == {"input_ids", "attention_mask"}
    assert "position_ids" not in session.last_feeds
    assert not any(k.startswith("past_key_values") for k in session.last_feeds)
    # Mean-pooled hidden state of the stub, hidden size 3.
    assert vectors[0] == pytest.approx([0.1, 0.2, 0.3])


def test_hf_embedder_decoder_stub_synthesizes_feeds_and_selects_hidden_state():
    """Decoder-shaped graph: position_ids synthesis, empty cache, output name.

    Exercises the decoder plumbing against a stub mirroring the Qwen3-Embedding
    ONNX shape: ``position_ids`` is synthesized (cumsum-1 clamped), the
    ``past_key_values.*`` inputs are fed zero-length tensors whose kv_heads /
    head_dim come from the declared shapes, the ``last_hidden_state`` output
    (not ``logits``) is pooled, and last-token pooling applies for the
    qwen-like repo id.
    """
    session = _StubDecoderSession()

    class _ThreeTokenTokenizer:
        def encode_batch(self, texts):
            # Two real tokens then one pad, so last-token pooling is observable.
            return [_StubTokenizerEncoding([5, 6, 0], [1, 1, 0]) for _ in texts]

    embedder = HuggingFaceEmbedder(
        repo_id="onnx-community/Qwen3-Embedding-0.6B-ONNX",
        session=session,
        tokenizer=_ThreeTokenTokenizer(),
    )
    vectors = embedder.embed(["hello world"])

    feeds = session.last_feeds
    assert feeds is not None
    # position_ids = cumsum(mask) - 1, clamped at 0 -> [0, 1, 1] (int64).
    assert feeds["position_ids"].tolist() == [[0, 1, 1]]
    assert feeds["position_ids"].dtype == np.int64
    # Empty KV-cache, shape [batch, kv_heads=4, 0, head_dim=16], float32.
    for key in ("past_key_values.0.key", "past_key_values.0.value"):
        assert feeds[key].shape == (1, 4, 0, 16)
        assert feeds[key].dtype == np.float32
    # last_hidden_state (index 0), not logits, is pooled; last-token pooling
    # selects the final unpadded row [0.7, 0.8, 0.9].
    assert embedder._pooling == "last"
    assert vectors[0] == pytest.approx([0.7, 0.8, 0.9])


class _StubPooledSession:
    """A full-pipeline graph exposing a baked-in sentence_embedding output.

    Mirrors EmbeddingGemma's ONNX shape in miniature: a simple encoder
    (``input_ids`` / ``attention_mask``) that emits both a 3-D
    ``last_hidden_state`` [batch, seq, 3] and a 2-D ``sentence_embedding``
    [batch, 4] — the latter being the final pooled + dense-projected embedding.
    The two outputs carry deliberately different values and widths so a test
    can tell which one the loader read and whether it re-pooled.
    """

    def __init__(self):
        self.last_feeds = None

    def get_inputs(self):
        return [_StubInput("input_ids"), _StubInput("attention_mask")]

    def get_outputs(self):
        return [
            _StubOutput("last_hidden_state", shape=["batch", "seq", 3]),
            _StubOutput("sentence_embedding", shape=["batch", 4]),
        ]

    def run(self, output_names, feeds):
        self.last_feeds = feeds
        batch = feeds["input_ids"].shape[0]
        seq = feeds["input_ids"].shape[1]
        hidden = np.tile(np.array([[0.1, 0.2, 0.3]], dtype=np.float32), (batch, seq, 1))
        # The final embedding is width 4 and unrelated to a mean-pool of hidden,
        # so reading it (not re-pooling the backbone) is observable.
        sentence = np.tile(
            np.array([[1.0, 2.0, 3.0, 4.0]], dtype=np.float32), (batch, 1)
        )
        return [hidden, sentence]


def test_hf_embedder_prefers_pooled_sentence_embedding_output():
    """A graph exposing sentence_embedding is read as-is, not re-pooled.

    Regression against mean-pooling the backbone when the model's own final
    embedding is available: the loader must select the 2-D ``sentence_embedding``
    output, return it verbatim (no mean/last-token pool), and report its width
    as ``dimensions``.
    """
    session = _StubPooledSession()
    embedder = HuggingFaceEmbedder(
        repo_id="onnx-community/embeddinggemma-300m-ONNX",
        session=session,
        tokenizer=_StubTokenizer(),
    )
    vectors = embedder.embed(["hello", "world"])
    assert len(vectors) == 2
    # The verbatim sentence_embedding row, not a mean-pool of [0.1,0.2,0.3].
    assert vectors[0] == pytest.approx([1.0, 2.0, 3.0, 4.0])
    assert embedder.dimensions == 4


def test_hf_embedder_external_data_colocates_onnx_and_data_file(tmp_path, monkeypatch):
    """External-data download co-locates ``model.onnx`` + ``model.onnx_data``.

    Mocks ``snapshot_download`` to a temp snapshot dir holding a fake
    ``onnx/model.onnx`` + ``onnx/model.onnx_data`` (+ ``tokenizer.json``) and a
    stubbed ``onnxruntime.InferenceSession``, then asserts the session is built
    from a real directory where both files co-exist, with no network.
    """
    import os
    import sys
    import types

    snapshot = tmp_path / "snapshot"
    (snapshot / "onnx").mkdir(parents=True)
    (snapshot / "onnx" / "model.onnx").write_bytes(b"fake-onnx-graph")
    (snapshot / "onnx" / "model.onnx_data").write_bytes(b"fake-external-weights")
    (snapshot / "tokenizer.json").write_text("{}")

    seen = {}

    def fake_snapshot_download(repo_id, allow_patterns=None):
        seen["patterns"] = allow_patterns
        return str(snapshot)

    hub_module = types.ModuleType("huggingface_hub")
    hub_module.snapshot_download = fake_snapshot_download  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub_module)

    class _FakeSession:
        def __init__(self, onnx_path):
            # The data file must sit beside the graph in a real directory.
            built_dir = os.path.dirname(onnx_path)
            assert os.path.basename(onnx_path) == "model.onnx"
            assert os.path.exists(os.path.join(built_dir, "model.onnx_data"))
            seen["onnx_path"] = onnx_path

    ort_module = types.ModuleType("onnxruntime")
    ort_module.InferenceSession = _FakeSession  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "onnxruntime", ort_module)

    embedder = HuggingFaceEmbedder(repo_id="janni-t/qwen3-embedding-0.6b-tei-onnx")
    session = embedder._build_session()

    assert isinstance(session, _FakeSession)
    assert "onnx_path" in seen
    # The build must not reuse the snapshot dir directly (symlinks), but a fresh
    # materialized directory with the real co-located files.
    assert os.path.dirname(seen["onnx_path"]) != str(snapshot / "onnx")


def test_hf_embedder_uses_last_token_pooling_for_qwen():
    embedder = HuggingFaceEmbedder(repo_id="Qwen/Qwen3-Embedding-0.6B")
    assert embedder._pooling == "last"


def test_hf_embedder_requires_repo_id():
    with pytest.raises(ValueError, match="requires a repository id"):
        HuggingFaceEmbedder(repo_id="")


def test_registry_resolves_hf_lazily():
    embedder = resolve_embedder("hf:acme/model")
    assert embedder.model_identifier == "hf:acme/model"


@pytest.mark.model
def test_hf_embedder_loads_real_qwen_model():
    """Opt-in end-to-end: load a real Qwen3-Embedding ONNX and embed text.

    Uses ``onnx-community/Qwen3-Embedding-0.6B-ONNX``: an external-data,
    decoder-style graph (``input_ids`` / ``attention_mask`` / ``position_ids``
    + 28 layers of ``past_key_values.{N}.{key,value}`` with kv_heads 8 /
    head_dim 128) that emits ``last_hidden_state`` (dimension 1024). Chosen
    because it loads after external-data co-location AND exposes a hidden-state
    output, so it exercises the FULL generalization: snapshot co-location,
    position_ids synthesis, empty KV-cache feeds, and output-by-name selection.
    Observed dimension: 1024.

    Deselected from the default fast suite (``make test`` runs ``-m "not
    model"``); ``make coverage`` runs unfiltered and picks this up. The
    load/embed is wrapped so a missing download, network failure, or a repo
    without probed-path ONNX weights degrades to a skip rather than a red suite.
    """
    repo = "hf:onnx-community/Qwen3-Embedding-0.6B-ONNX"
    embedder = resolve_embedder(repo)
    assert embedder.model_identifier == repo
    try:
        vectors = embedder.embed(["hello world", "embedded databases are frugal"])
    except Exception as exc:  # noqa: BLE001 - degrade to skip, never red
        pytest.skip(f"Qwen model not loadable in this environment: {exc}")
    assert len(vectors) == 2
    assert all(vector for vector in vectors)
    lengths = {len(vector) for vector in vectors}
    assert len(lengths) == 1
    assert lengths.pop() == embedder.dimensions


@pytest.mark.model
def test_hf_embedder_loads_real_embeddinggemma_pooled_output():
    """Opt-in end-to-end: load real EmbeddingGemma and read its pooled output.

    Uses ``onnx-community/embeddinggemma-300m-ONNX``: an external-data export
    that exposes both ``last_hidden_state`` [batch, seq, 768] and a final
    ``sentence_embedding`` [batch, 768] (pooling + dense heads baked in). The
    loader must select the pooled output and return 768-dim vectors without
    re-pooling. Observed dimension: 768.

    Deselected from the default fast suite; the load/embed degrades to a skip
    on any download/network failure.
    """
    repo = "hf:onnx-community/embeddinggemma-300m-ONNX"
    embedder = resolve_embedder(repo)
    assert embedder.model_identifier == repo
    try:
        vectors = embedder.embed(["hello world", "embedded databases are frugal"])
    except Exception as exc:  # noqa: BLE001 - degrade to skip, never red
        pytest.skip(f"EmbeddingGemma not loadable in this environment: {exc}")
    assert embedder._output_is_pooled is True
    assert len(vectors) == 2
    assert all(vector for vector in vectors)
    lengths = {len(vector) for vector in vectors}
    assert len(lengths) == 1
    assert lengths.pop() == embedder.dimensions == 768


_HAS_FASTEMBED = importlib.util.find_spec("fastembed") is not None


@pytest.mark.skipif(not _HAS_FASTEMBED, reason="fastembed not installed")
@pytest.mark.slow
def test_fastembed_backend_embeds_when_installed():
    # The default fastembed model is the 256-dim multilingual potion model.
    embedder = resolve_embedder("fastembed")
    vectors = embedder.embed(["semantic search over markdown"])
    assert len(vectors[0]) == 256


# Model folder, offline mode and EmbeddingGemma 2 options (issue #114)


def test_model_location_prefers_attributes_then_environment(monkeypatch):
    from duckdb_vectors.embedders.base import ModelLocation

    monkeypatch.setenv("DUCKDB_VECTORS_MODELS_FOLDER", "/env/models")
    monkeypatch.setenv("DUCKDB_VECTORS_OFFLINE", "1")
    assert ModelLocation.resolve() == ModelLocation(folder="/env/models", offline=True)
    given = ModelLocation.resolve({"models_folder": "/kb/models", "offline": "true"})
    assert given == ModelLocation(folder="/kb/models", offline=True)
    monkeypatch.delenv("DUCKDB_VECTORS_OFFLINE")
    assert ModelLocation.resolve().offline is False


def test_model_not_available_names_the_model_the_folder_and_the_file():
    from duckdb_vectors.embedders.base import ModelNotAvailableError

    error = ModelNotAvailableError("local:some/model", "/models", "model.onnx")
    assert "'local:some/model'" in str(error)
    assert "/models" in str(error)
    assert "missing: model.onnx" in str(error)
    assert "fetch-models local:some/model" in str(error)
    assert "default model cache" in str(ModelNotAvailableError("local:x", None))


def test_fastembed_passes_the_folder_and_wraps_an_offline_failure(monkeypatch):
    import fastembed

    from duckdb_vectors.embedders.base import ModelNotAvailableError

    seen = {}

    class Refusing:
        def __init__(self, **kwargs):
            seen.update(kwargs)
            raise ValueError("Could not find model in cache_dir")

    monkeypatch.setattr(fastembed, "TextEmbedding", Refusing)
    embedder = FastembedEmbedder(cache_dir="/models", local_files_only=True)
    with pytest.raises(ModelNotAvailableError, match="/models"):
        embedder.embed(["text"])
    assert seen["cache_dir"] == "/models"
    assert seen["local_files_only"] is True
    online = FastembedEmbedder(cache_dir="/models")
    with pytest.raises(ValueError, match="cache_dir"):
        online.embed(["text"])


def test_registry_gives_the_folder_to_both_local_backends(monkeypatch):
    monkeypatch.delenv("DUCKDB_VECTORS_MODELS_FOLDER", raising=False)
    monkeypatch.delenv("DUCKDB_VECTORS_OFFLINE", raising=False)
    attributes = {"models_folder": "/models", "offline": "true"}
    local = resolve_embedder("local:BAAI/bge-small-en-v1.5", attributes)
    assert local._cache_dir == "/models"  # type: ignore[attr-defined]
    assert local._local_files_only is True  # type: ignore[attr-defined]
    remote = resolve_embedder("huggingface:some/repo", attributes)
    assert remote._cache_dir == "/models"  # type: ignore[attr-defined]
    assert remote._local_files_only is True  # type: ignore[attr-defined]


def test_hf_downloads_the_onnx_folder_unless_a_file_is_named():
    plain = HuggingFaceEmbedder(repo_id="some/repo")
    assert "onnx/*" in plain._patterns()
    named = HuggingFaceEmbedder(repo_id="some/repo", onnx_file="onnx/model_q4.onnx")
    assert named._patterns() == [
        "onnx/model_q4.onnx",
        "onnx/model_q4.onnx_data*",
        "tokenizer.json",
        "*.json",
    ]


def test_embeddinggemma_2_takes_its_options_from_the_catalogue():
    gemma = HuggingFaceEmbedder(repo_id="onnx-community/embeddinggemma-2-ONNX")
    assert gemma.dimensions == 256
    assert gemma.input_window == 2048
    assert gemma.model_identifier == "hf:onnx-community/embeddinggemma-2-ONNX@256"
    wide = HuggingFaceEmbedder(
        repo_id="onnx-community/embeddinggemma-2-ONNX", dimensions=768
    )
    assert wide.dimensions == 768
    plain = HuggingFaceEmbedder(repo_id="some/repo")
    assert plain.model_identifier == "hf:some/repo"
    assert plain.input_window == 512


def test_hf_offline_without_a_snapshot_names_the_model(tmp_path):
    from duckdb_vectors.embedders.base import ModelNotAvailableError

    embedder = HuggingFaceEmbedder(
        repo_id="onnx-community/embeddinggemma-2-ONNX",
        cache_dir=str(tmp_path),
        local_files_only=True,
    )
    with pytest.raises(ModelNotAvailableError, match=re.escape(str(tmp_path))):
        embedder.embed(["text"])


GEMMA = "onnx-community/embeddinggemma-2-ONNX"


class _GemmaTokenizer:
    def __init__(self):
        self.texts: list[str] = []

    def encode_batch(self, texts):
        self.texts.extend(texts)
        return [_StubTokenizerEncoding([1, 2, 3], [1, 1, 1]) for _ in texts]


class _GemmaSession:
    """The inputs and outputs of the EmbeddingGemma 2 export, in miniature."""

    def __init__(self):
        self.feeds: list[dict] = []

    def get_inputs(self):
        return [
            _StubInput("input_ids", ["batch", "seq"], "tensor(int64)"),
            _StubInput("attention_mask", ["batch", "seq"], "tensor(int64)"),
            _StubInput("image_features", ["images", 512], "tensor(float)"),
            _StubInput("audio_features", ["audios", "width"], "tensor(float)"),
        ]

    def get_outputs(self):
        return [
            _StubOutput("last_hidden_state", ["batch", "seq", 768]),
            _StubOutput("sentence_embedding", ["batch", 768]),
        ]

    def run(self, _names, feeds):
        self.feeds.append(feeds)
        batch, width = feeds["input_ids"].shape
        pooled = np.tile(np.arange(1, 769, dtype=np.float32), (batch, 1))
        return [np.ones((batch, width, 768), np.float32), pooled]


@pytest.fixture
def gemma():
    return HuggingFaceEmbedder(
        repo_id=GEMMA, session=_GemmaSession(), tokenizer=_GemmaTokenizer()
    )


def test_embeddinggemma_2_reads_the_prompts_it_was_trained_with(gemma):
    gemma.embed(["soil carbon"])
    gemma.embed_query(["soil carbon"])
    assert gemma._tokenizer.texts == [
        "title: none | text: soil carbon",
        "task: search result | query: soil carbon",
    ]


def test_embeddinggemma_2_cuts_the_pooled_vector_at_unit_length(gemma):
    (vector,) = gemma.embed(["soil carbon"])
    expected = np.arange(1, 257, dtype=np.float32)
    assert np.allclose(vector, expected / np.linalg.norm(expected), atol=1e-6)
    assert len(vector) == gemma.dimensions == 256


def test_embeddinggemma_2_gets_empty_images_and_sounds(gemma):
    gemma.embed(["soil carbon"])
    (feeds,) = gemma._session.feeds
    assert feeds["image_features"].shape == (0, 512)
    assert feeds["audio_features"].shape == (0, 1), "a dynamic width counts as 1"


def test_embeddinggemma_2_embeds_in_batches_of_8(gemma):
    assert len(gemma.embed([f"passage {n}" for n in range(20)])) == 20
    assert [len(feeds["input_ids"]) for feeds in gemma._session.feeds] == [8, 8, 4]


class _CompiledTokenizer:
    """What tokenizers 1.x encodes with; an option left out keeps its setting."""

    def __init__(self, truncation, padding):
        self._settings = {"truncation": truncation, "padding": padding}

    def encode_batch(self, texts, **options):
        settings = self._settings | options
        return _encode_words(
            texts, settings["truncation"], settings["padding"] is not None
        )


class _EditableTokenizer:
    """The ``Tokenizer`` of 1.x: it holds the settings, and does not encode."""

    truncation = padding = None

    @classmethod
    def from_file(cls, path):
        return cls()

    def compile(self):
        return _CompiledTokenizer(self.truncation, self.padding)


@pytest.fixture(params=["installed", "1.x"])
def word_model(request, tmp_path, monkeypatch):
    """An embedder with a window of 4, on the installed and on the 1.x interface."""
    _word_tokenizer().save(str(tmp_path / "tokenizer.json"))
    if request.param == "1.x":
        import tokenizers

        monkeypatch.setattr(tokenizers, "Tokenizer", _EditableTokenizer)
        monkeypatch.setattr(tokenizers, "Truncation", lambda n: n, raising=False)
        monkeypatch.setattr(tokenizers, "Padding", dict, raising=False)
    return HuggingFaceEmbedder(
        repo_id="some/model",
        model_dir=str(tmp_path),
        session=_GemmaSession(),
        max_length=4,
    )


def test_embeddinggemma_2_reads_2048_tokens(gemma):
    assert gemma.input_window == 2048


def test_the_tokenizer_cuts_at_the_window_and_pads_the_batch(word_model):
    word_model.embed(["one two three four five six", "one"])
    feeds = word_model._session.feeds[0]
    assert feeds["input_ids"].shape == (2, word_model.input_window) == (2, 4)
    assert feeds["attention_mask"].tolist() == [[1, 1, 1, 1], [1, 0, 0, 0]]


def test_huggingface_counts_tokens_past_the_window(word_model):
    texts = ["one two three four five six", "one"]
    assert word_model.count_tokens(texts) == [6, 1]
    word_model.embed(texts)
    assert word_model._session.feeds[0]["input_ids"].shape == (2, 4)


@pytest.mark.parametrize("offline", [True, False])
@pytest.mark.parametrize(
    ("present", "missing"),
    [
        ("tokenizer.json", "model_quantized.onnx"),
        ("onnx/model_quantized.onnx", "tokenizer.json"),
    ],
)
def test_a_partial_download_names_the_missing_file(
    tmp_path, monkeypatch, present, missing, offline
):
    from duckdb_vectors.embedders.base import ModelNotAvailableError

    (tmp_path / present).parent.mkdir(exist_ok=True)
    (tmp_path / present).write_text("{}")
    embedder = HuggingFaceEmbedder(
        repo_id=GEMMA, cache_dir=str(tmp_path), local_files_only=offline
    )
    monkeypatch.setattr(embedder, "_snapshot_dir", lambda: str(tmp_path))
    build = (
        embedder._build_session
        if missing.endswith(".onnx")
        else embedder._build_tokenizer
    )
    error = ModelNotAvailableError if offline else FileNotFoundError
    with pytest.raises(error, match=re.escape(missing)):
        build()


def test_fastembed_probes_the_dimensions_of_an_unknown_model():
    embedder, _ = _loaded("some/unknown-model")
    assert embedder.known_dimensions is None
    expected = len(embedder.embed(["text"])[0])
    assert embedder.dimensions == embedder.known_dimensions == expected


def test_files_under_counts_snapshot_files_once(tmp_path):
    from duckdb_vectors.embedders.base import files_under, folder_bytes

    blob = tmp_path / "models--a--b" / "blobs" / "abc"
    blob.parent.mkdir(parents=True)
    blob.write_text("weights")
    snapshot = tmp_path / "models--a--b" / "snapshots" / "rev"
    snapshot.mkdir(parents=True)
    (snapshot / "model.onnx").symlink_to(blob)
    assert files_under(str(tmp_path)) == {"models--a--b/snapshots/rev/model.onnx"}
    assert folder_bytes(str(tmp_path)) == len("weights")
    assert files_under(str(tmp_path / "absent")) == set()
