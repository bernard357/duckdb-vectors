"""The default model, read from disk by row instead of loaded whole."""

import shutil
from pathlib import Path

import numpy as np
import pytest

from duckdb_vectors.embedders import fastembed as local
from duckdb_vectors.embedders.base import ModelNotAvailableError
from duckdb_vectors.embedders.fastembed import FastembedEmbedder
from duckdb_vectors.embedders.static_table import find_table, open_static_model

FIXTURE = Path(__file__).parent.parent / "fixtures" / "static-model"
SPEC = "26-embedding-backends"
ALL = ("model.onnx", "tokenizer.json", "tokenizer_config.json")
TEXTS = [
    "backup keys",
    "night page backup night",
    "",
    "nothing known here",
    "nothing backup",
    "клю́ч sauvegarde",
    "page " * 20 + "keys",
    "nothing " * 8 + "keys",
]


def _tokenizer():
    from fastembed.common.preprocessor_utils import load_tokenizer

    return load_tokenizer(FIXTURE)[0]


def _onnx_runtime(folder: Path) -> np.ndarray:
    """The vectors of the texts, as ONNX Runtime computes them."""
    import onnxruntime

    encodings = _tokenizer().encode_batch(TEXTS)
    feeds = {
        "input_ids": np.array([e.ids for e in encodings], np.int64),
        "attention_mask": np.array([e.attention_mask for e in encodings], np.int64),
    }
    session = onnxruntime.InferenceSession(str(folder / "model.onnx"))
    vectors = session.run(None, feeds)[0]
    # As fastembed does after the model. An empty text keeps its zeros.
    return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)


def _fastembed_runs_onnx() -> bool:
    """Whether fastembed has the default model as an ONNX file, until 0.9."""
    from fastembed import TextEmbedding

    models = {entry["model"]: entry for entry in TextEmbedding.list_supported_models()}
    return models[local.DEFAULT_MODEL]["model_file"] == "model.onnx"


@pytest.fixture
def embedder(monkeypatch):
    """The default embedder, on the small model of the fixtures."""
    return _embedder_on(FIXTURE, monkeypatch)


def _embedder_on(folder: Path, monkeypatch) -> FastembedEmbedder:
    embedder = FastembedEmbedder()
    monkeypatch.setattr(local, "_cached_static", lambda _cache_dir: None)
    monkeypatch.setattr(
        embedder, "_where", lambda: {"specific_model_path": str(folder)}
    )
    return embedder


@pytest.fixture
def no_onnx_runtime(monkeypatch):
    """Fails the test when ONNX Runtime loads a model."""
    import onnxruntime

    def refuse(*_args, **_kwargs):
        raise AssertionError("ONNX Runtime loaded the model")

    monkeypatch.setattr(onnxruntime, "InferenceSession", refuse)


@pytest.mark.requirement(SPEC, "FR-006")
def test_the_vectors_are_those_of_onnx_runtime(embedder):
    expected = _onnx_runtime(FIXTURE)
    assert np.allclose(embedder.embed(TEXTS), expected, rtol=0, atol=1e-6)
    assert embedder._static is not None


@pytest.mark.requirement(SPEC, "FR-006")
def test_a_text_has_the_same_vector_alone_and_in_a_large_batch(embedder):
    texts = TEXTS * 80
    batch = embedder.embed(texts)
    assert len(batch) == len(texts)
    for text, vector in zip(TEXTS, batch, strict=False):
        assert embedder.embed([text]) == [vector]


@pytest.mark.requirement(SPEC, "FR-007")
def test_the_default_model_does_not_load_onnx_runtime(embedder, no_onnx_runtime):
    (vector,) = embedder.embed(["backup"])
    assert len(vector) == 256
    assert all(type(value) is float for value in vector)


@pytest.mark.requirement(SPEC, "FR-007")
def test_the_table_stays_on_disk():
    table = find_table((FIXTURE / "model.onnx").read_bytes())
    assert (table.rows, table.dimensions, table.ignored) == (8, 256, 1)
    model = open_static_model(FIXTURE, _tokenizer)
    assert isinstance(model.table.base, np.memmap)


@pytest.mark.requirement(SPEC, "FR-010")
def test_a_model_in_use_can_be_moved(tmp_path):
    """As an installer does; on Windows, this needs a shared file."""
    for name in ALL:
        shutil.copy(FIXTURE / name, tmp_path / name)
    model = open_static_model(tmp_path, _tokenizer)
    before = np.array(list(model.embed(TEXTS)))
    (tmp_path / "model.onnx").rename(tmp_path / "moved.onnx")
    assert np.array_equal(np.array(list(model.embed(TEXTS))), before)


@pytest.mark.requirement(SPEC, "FR-007")
def test_one_tokenizer_embeds_and_counts_past_the_window(embedder, monkeypatch):
    from tokenizers import Tokenizer

    before = embedder.embed(TEXTS)

    def refuse(_text):
        raise AssertionError("a second tokenizer was made")

    monkeypatch.setattr(Tokenizer, "from_str", staticmethod(refuse), raising=False)
    assert embedder.input_window == 8
    assert embedder.count_tokens(["page " * 20 + "keys", "", "keys"]) == [21, 0, 1]
    assert embedder.embed(TEXTS) == before


def _damaged(name: str) -> bytes:
    data = (FIXTURE / "model.onnx").read_bytes()
    return {
        "cut": data[: len(data) // 2],
        "another operation": data.replace(b"ReduceL2", b"ReduceL1"),
        "not a model": b"version https://git-lfs.github.com/spec/v1\n",
        "empty": b"",
    }[name]


@pytest.mark.parametrize("name", ["cut", "another operation", "not a model", "empty"])
@pytest.mark.requirement(SPEC, "FR-008")
def test_a_file_of_another_form_has_no_table(name):
    assert find_table(_damaged(name)) is None


@pytest.mark.skipif(not _fastembed_runs_onnx(), reason="needs fastembed 0.9")
@pytest.mark.requirement(SPEC, "FR-008")
def test_a_model_of_another_form_runs_in_onnx_runtime(tmp_path, monkeypatch):
    folder = tmp_path / "model"
    shutil.copytree(FIXTURE, folder)
    (folder / "model.onnx").write_bytes(_damaged("another operation"))
    embedder = _embedder_on(folder, monkeypatch)
    expected = _onnx_runtime(folder)
    assert np.allclose(embedder.embed(TEXTS), expected, rtol=0, atol=1e-6)
    assert embedder._static is None
    assert embedder.input_window == 8
    assert embedder.count_tokens(["page " * 20]) == [20]


def _cache(folder: Path, *names: str) -> Path:
    """A cache folder as Hugging Face lays it out, with the small model."""
    model = folder / "models--minishlab--potion-multilingual-128m-onnx"
    snapshot = model / "snapshots" / "abc"
    snapshot.mkdir(parents=True)
    (model / "refs").mkdir()
    (model / "refs" / "main").write_text("abc")
    for name in names:
        shutil.copy(FIXTURE / name, snapshot / name)
    return folder


@pytest.mark.parametrize("given", ["models_folder", "FASTEMBED_CACHE_PATH"])
@pytest.mark.requirement(SPEC, "FR-009")
def test_the_file_of_former_releases_is_used_again(tmp_path, monkeypatch, given):
    import fastembed

    def refuse(**_kwargs):
        raise AssertionError("fastembed looked for the model")

    monkeypatch.setattr(fastembed, "TextEmbedding", refuse)
    folder = str(_cache(tmp_path / "models", *ALL))
    if given == "models_folder":
        embedder = FastembedEmbedder(cache_dir=folder, local_files_only=True)
    else:
        monkeypatch.setenv("FASTEMBED_CACHE_PATH", folder)
        embedder = FastembedEmbedder(local_files_only=True)
    expected = _onnx_runtime(FIXTURE)
    assert np.allclose(embedder.embed(TEXTS), expected, rtol=0, atol=1e-6)


@pytest.mark.parametrize("names", [(), ("model.onnx",), ALL[1:]])
@pytest.mark.requirement(SPEC, "FR-009")
def test_a_partial_cache_offline_names_the_model(tmp_path, names):
    folder = str(_cache(tmp_path / "models", *names))
    embedder = FastembedEmbedder(cache_dir=folder, local_files_only=True)
    with pytest.raises(ModelNotAvailableError, match="potion-multilingual-128M"):
        embedder.embed(["backup"])


@pytest.mark.requirement(SPEC, "FR-007")
def test_the_static_model_of_a_later_fastembed_is_mapped_and_counted(monkeypatch):
    """fastembed 0.10 finds ``model.safetensors``, and keeps the table mapped."""
    import fastembed

    table = find_table((FIXTURE / "model.onnx").read_bytes())
    seen = {}

    class Inner:
        _model_dir = "a folder with no ONNX file"
        embeddings = np.memmap(
            FIXTURE / "model.onnx",
            "<f4",
            mode="r",
            offset=table.offset,
            shape=(table.rows, table.dimensions),
        )
        weights = token_mapping = None
        unk_token_id = 1
        tokenizer = _tokenizer()

    class Later:
        def __init__(self, **kwargs):
            seen.update(kwargs)
            self.model = Inner()

        def embed(self, texts):
            return [np.zeros(256) for _ in texts]

    monkeypatch.setattr(local, "_cached_static", lambda _cache_dir: None)
    monkeypatch.setattr(fastembed, "TextEmbedding", Later)
    embedder = FastembedEmbedder()
    expected = _onnx_runtime(FIXTURE)
    assert np.allclose(embedder.embed(TEXTS), expected, rtol=0, atol=1e-6)
    assert seen["mmap"] is True
    assert embedder.count_tokens(["page " * 20]) == [20]


def test_another_model_is_loaded_as_before(monkeypatch):
    import fastembed

    seen = {}

    class Recorder:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    monkeypatch.setattr(fastembed, "TextEmbedding", Recorder)
    FastembedEmbedder("BAAI/bge-small-en-v1.5")._load()
    assert "lazy_load" not in seen


@pytest.mark.model
@pytest.mark.requirement(SPEC, "FR-006")
def test_the_real_model_gives_the_vectors_of_fastembed():
    from fastembed import TextEmbedding

    texts = [
        "refund window",
        "Comment installer le paquet hors ligne ?",
        "返金の期限はいつですか",
        "كيف أثبت الحزمة",
        "ошибка E4711 🎉\n\ttab",
        "a\U000f1234b \U000f1235",
        "",
        "word " * 900,
    ]
    embedder = FastembedEmbedder()
    vectors = embedder.embed(texts)
    assert embedder._static is not None
    expected = np.array(
        list(TextEmbedding("minishlab/potion-multilingual-128M").embed(texts))
    )
    assert np.allclose(vectors, expected, rtol=0, atol=1e-6)
