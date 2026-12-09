"""Steps of the offline model scenarios in ``features/`` (issue #114).

No scenario reaches the network: every socket connection fails the test, and
downloads are stubs that write placeholder files into the model folder.
"""

import json
import shlex
import socket
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors.cli import main
from duckdb_vectors.embedders.base import ModelNotAvailableError
from duckdb_vectors.embedders.huggingface import HuggingFaceEmbedder
from duckdb_vectors.embedders.registry import resolve_embedder

ROOT = Path(__file__).resolve().parent.parent
GEMMA = "onnx-community/embeddinggemma-2-ONNX"
POTION_SOURCE = "minishlab/potion-multilingual-128m-onnx"

scenarios(
    str(ROOT / "features" / "a-missing-model-fails-at-once.feature"),
    str(ROOT / "features" / "a-model-is-fetched-for-an-offline-machine.feature"),
    str(ROOT / "features" / "a-long-window-model-embeds-long-chunks.feature"),
)


@pytest.fixture
def world(tmp_path, monkeypatch):
    connections: list[object] = []

    def refuse(self, address):
        connections.append(address)
        raise OSError("the network is blocked in this test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DUCKDB_VECTORS_MODELS_FOLDER", raising=False)
    monkeypatch.delenv("DUCKDB_VECTORS_OFFLINE", raising=False)
    return {
        "tmp": tmp_path,
        "connections": connections,
        "monkeypatch": monkeypatch,
        "downloads": [],
        "runs": [],
    }


# Model folders and the offline mode


@given("a model folder")
@given("an empty model folder")
def model_folder(world: dict) -> None:
    world["folder"] = world["tmp"] / "models"
    world["folder"].mkdir()


@given(
    parsers.parse(
        'a model folder that holds the tokenizer of "huggingface:{repo}" '
        "but not its ONNX file"
    )
)
def partial_model_folder(world: dict, repo: str) -> None:
    model_folder(world)
    world["partial"] = True
    revision = "0" * 40
    cache = world["folder"] / f"models--{repo.replace('/', '--')}"
    (cache / "refs").mkdir(parents=True)
    (cache / "refs" / "main").write_text(revision)
    snapshot = cache / "snapshots" / revision
    snapshot.mkdir(parents=True)
    (snapshot / "tokenizer.json").write_text("{}")


@given("the offline mode is on")
def offline_mode(world: dict) -> None:
    patch = world["monkeypatch"]
    patch.setenv("DUCKDB_VECTORS_MODELS_FOLDER", str(world["folder"]))
    patch.setenv("DUCKDB_VECTORS_OFFLINE", "true")


def _record_lookups(world: dict) -> None:
    """Stub both libraries so that a load only records where it looked."""
    import fastembed
    import huggingface_hub

    lookups = world.setdefault("lookups", [])

    class Recorder:
        def __init__(self, **kwargs):
            lookups.append(kwargs)

    def snapshot_download(**kwargs):
        lookups.append(kwargs)
        return str(world["folder"])

    world["monkeypatch"].setattr(fastembed, "TextEmbedding", Recorder)
    world["monkeypatch"].setattr(
        huggingface_hub, "snapshot_download", snapshot_download
    )


@when(parsers.parse('the "{spec}" model is loaded'))
def load_model(world: dict, spec: str) -> None:
    if not world.get("partial") and "lookups" not in world:
        _record_lookups(world)
    embedder = resolve_embedder(spec)
    try:
        if spec.startswith("local:"):
            embedder._load()  # type: ignore[attr-defined]
        elif world.get("partial"):
            embedder._ensure_loaded()  # type: ignore[attr-defined]
        else:
            embedder._snapshot_dir()  # type: ignore[attr-defined]
    except ModelNotAvailableError as error:
        world["error"] = error


@then("each model was looked for in the model folder only")
def looked_in_folder(world: dict) -> None:
    lookups = world["lookups"]
    assert len(lookups) == 2
    for lookup in lookups:
        assert lookup["cache_dir"] == str(world["folder"])
        assert lookup["local_files_only"] is True


@then("no network connection was attempted")
def no_network(world: dict) -> None:
    assert world["connections"] == []


@then(parsers.parse('it fails with "{text}"'))
def fails_with(world: dict, text: str) -> None:
    error = world.get("error")
    assert isinstance(error, ModelNotAvailableError), error
    assert text in str(error)


# The command line


def _run(world: dict, args: str) -> None:
    patch = world["monkeypatch"]
    patch.setattr(sys, "argv", ["duckdb-vectors", *shlex.split(args)])
    capture = world["capsys"]
    capture.readouterr()
    start = time.monotonic()
    try:
        main()
        code = 0
    except SystemExit as stop:
        code = stop.code if isinstance(stop.code, int) else 1
    out, err = capture.readouterr()
    world["runs"].append(
        {"code": code, "out": out, "err": err, "seconds": time.monotonic() - start}
    )


@pytest.fixture(autouse=True)
def _capsys(world, capsys):
    world["capsys"] = capsys


@when(parsers.re(r'duckdb-vectors runs "(?P<args>[^"]+)"$'))
def runs(world: dict, args: str) -> None:
    _run(world, args)


@then(parsers.re(r"it exits with status (?P<status>\d+)$"))
def exits_with(world: dict, status: str) -> None:
    run = world["runs"][-1]
    assert run["code"] == int(status), run


@then(
    parsers.re(r"it exits with status (?P<status>\d+) in under (?P<limit>\d+) seconds")
)
def exits_quickly(world: dict, status: str, limit: str) -> None:
    exits_with(world, status)
    assert world["runs"][-1]["seconds"] < int(limit)


@then(parsers.re(r'the output says "(?P<text>[^"]+)"$'))
def output_says(world: dict, text: str) -> None:
    run = world["runs"][-1]
    assert text in run["out"] + run["err"], run


@then("the output names the model folder")
def output_names_folder(world: dict) -> None:
    run = world["runs"][-1]
    assert str(world["folder"]) in run["out"] + run["err"]


# Fetching


@given("downloads that write stub files")
def stub_downloads(world: dict) -> None:
    import fastembed
    import huggingface_hub

    import duckdb_vectors.embedders.fastembed as local

    downloads = world["downloads"]

    def write(cache_dir: str, repo_id: str, names: list[str]) -> str:
        snapshot = (
            Path(cache_dir)
            / f"models--{repo_id.replace('/', '--')}"
            / "snapshots"
            / "stub"
        )
        for name in names:
            if "*" in name:
                continue
            target = snapshot / name
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(name)
        return str(snapshot)

    def snapshot_download(**kwargs):
        downloads.append(kwargs)
        return write(kwargs["cache_dir"], kwargs["repo_id"], kwargs["allow_patterns"])

    class TextEmbedding:
        def __init__(self, model_name, cache_dir, **kwargs):
            downloads.append({"model": model_name, "cache_dir": cache_dir, **kwargs})
            write(cache_dir, POTION_SOURCE, ["model.onnx", "tokenizer.json"])

    patch = world["monkeypatch"]
    patch.setattr(huggingface_hub, "snapshot_download", snapshot_download)
    patch.setattr(fastembed, "TextEmbedding", TextEmbedding)
    patch.setattr(local, "_hf_source", lambda name: POTION_SOURCE)


@then("the output lists the files written and their size")
def lists_files(world: dict) -> None:
    payload = json.loads(world["runs"][-1]["out"])
    assert payload["files"]
    assert payload["bytes"] > 0


@then(parsers.parse('the folder "{name}" holds the files'))
def folder_holds(world: dict, name: str) -> None:
    payload = json.loads(world["runs"][-1]["out"])
    for file in payload["files"]:
        assert (world["tmp"] / name / file).exists()


@then(parsers.parse('the download asked for "{onnx}" and its data'))
def asked_for(world: dict, onnx: str) -> None:
    patterns = world["downloads"][0]["allow_patterns"]
    assert onnx in patterns
    assert f"{onnx}_data*" in patterns


@then(parsers.parse('the download did not ask for "{pattern}"'))
def did_not_ask(world: dict, pattern: str) -> None:
    for download in world["downloads"]:
        assert pattern not in download.get("allow_patterns", [])


@then("the second run wrote no file")
def second_run_wrote_nothing(world: dict) -> None:
    assert json.loads(world["runs"][-1]["out"])["files"] == []


# The long-window model


class _Encoding:
    def __init__(self, text: str):
        self.ids = [1, 2, 3]
        self.attention_mask = [1, 1, 1]
        self.text = text


class _Tokenizer:
    def __init__(self):
        self.texts: list[str] = []

    def encode_batch(self, texts):
        self.texts.extend(texts)
        return [_Encoding(text) for text in texts]


class _Port:
    def __init__(self, name, shape, type="tensor(float)"):
        self.name = name
        self.shape = shape
        self.type = type


class _GemmaGraph:
    """The inputs and outputs of the EmbeddingGemma 2 export, in miniature."""

    def __init__(self):
        self.runs: list[dict] = []

    def get_inputs(self):
        return [
            _Port("input_ids", ["batch", "seq"], "tensor(int64)"),
            _Port("attention_mask", ["batch", "seq"], "tensor(int64)"),
            _Port("image_features", ["images", 512]),
            _Port("video_features", ["videos", 512]),
            _Port("audio_features", ["audios", 512]),
        ]

    def get_outputs(self):
        return [
            _Port("last_hidden_state", ["batch", "seq", 768]),
            _Port("sentence_embedding", ["batch", 768]),
        ]

    def run(self, names, feeds):
        self.runs.append(feeds)
        batch = feeds["input_ids"].shape[0]
        hidden = np.ones((batch, feeds["input_ids"].shape[1], 768), np.float32)
        pooled = np.tile(np.arange(1, 769, dtype=np.float32), (batch, 1))
        return [hidden, pooled]


@given(parsers.parse('the "huggingface:{repo}" model with a stubbed graph'))
def stubbed_gemma(world: dict, repo: str) -> None:
    world["graph"] = _GemmaGraph()
    world["tokenizer"] = _Tokenizer()
    world["embedder"] = HuggingFaceEmbedder(
        repo_id=repo, session=world["graph"], tokenizer=world["tokenizer"]
    )


@when(parsers.parse('the passage "{text}" is embedded'))
def embed_passage(world: dict, text: str) -> None:
    world["vector"] = world["embedder"].embed([text])[0]


@when(parsers.parse('the query "{text}" is embedded'))
def embed_query(world: dict, text: str) -> None:
    world["vector"] = world["embedder"].embed_query([text])[0]


@when(parsers.parse("{count:d} passages are embedded"))
def embed_many(world: dict, count: int) -> None:
    world["embedder"].embed([f"passage {n}" for n in range(count)])


@then(parsers.parse('the graph read "{text}"'))
def graph_read(world: dict, text: str) -> None:
    assert text in world["tokenizer"].texts


@then(parsers.parse("the tokenizer cuts at {tokens:d} tokens"))
def tokenizer_cuts(world: dict, tokens: int) -> None:
    from tokenizers import Tokenizer
    from tokenizers.models import WordLevel

    folder = world["tmp"] / "model"
    folder.mkdir()
    Tokenizer(WordLevel({"[UNK]": 0}, unk_token="[UNK]")).save(
        str(folder / "tokenizer.json")
    )
    embedder = HuggingFaceEmbedder(repo_id=GEMMA, model_dir=str(folder))
    tokenizer = embedder._build_tokenizer()
    assert tokenizer.truncation["max_length"] == tokens
    assert embedder.input_window == tokens


@then(parsers.parse("the vector has {size:d} values"))
def vector_size(world: dict, size: int) -> None:
    assert len(world["vector"]) == size
    assert world["embedder"].dimensions == size


@then("the vector has unit length")
def unit_length(world: dict) -> None:
    assert abs(float(np.linalg.norm(world["vector"])) - 1.0) < 1e-5


@then(parsers.parse('the graph got empty "{first}", "{second}" and "{third}"'))
def empty_features(world: dict, first: str, second: str, third: str) -> None:
    feeds = world["graph"].runs[-1]
    for name in (first, second, third):
        assert feeds[name].shape == (0, 512)


@then(parsers.parse('the vector comes from "{name}"'))
def vector_source(world: dict, name: str) -> None:
    assert name == "sentence_embedding"
    expected = np.arange(1, 257, dtype=np.float32)
    expected = expected / np.linalg.norm(expected)
    assert np.allclose(world["vector"], expected, atol=1e-6)


@then(parsers.parse("the graph ran {runs:d} times with at most {size:d} texts"))
def batches(world: dict, runs: int, size: int) -> None:
    sizes = [feeds["input_ids"].shape[0] for feeds in world["graph"].runs]
    assert len(sizes) == runs
    assert max(sizes) <= size
