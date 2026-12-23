"""fetch-models: a model folder for a machine without network.

Downloads are stubs that write placeholder files: no test reaches the network.
"""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from duckdb_vectors.cli import app

# Plain, wide output: on CI Rich colours and wraps errors.
runner = CliRunner(env={"NO_COLOR": "1", "COLUMNS": "200", "TERM": "dumb"})
POTION = "local:minishlab/potion-multilingual-128M"
GEMMA = "huggingface:onnx-community/embeddinggemma-2-ONNX"


@pytest.fixture
def downloads(monkeypatch) -> list[dict]:
    """The requests made to both libraries, whose downloads are stubs."""
    import fastembed
    import huggingface_hub

    import duckdb_vectors.embedders.fastembed as local

    requests: list[dict] = []

    def write(cache_dir: str, repo_id: str, names: list[str]) -> str:
        name = f"models--{repo_id.replace('/', '--')}"
        snapshot = Path(cache_dir) / name / "snapshots" / "stub"
        for name in names:
            if "*" not in name:
                (snapshot / name).parent.mkdir(parents=True, exist_ok=True)
                (snapshot / name).write_text(name)
        return str(snapshot)

    def snapshot_download(**kwargs):
        requests.append(kwargs)
        return write(kwargs["cache_dir"], kwargs["repo_id"], kwargs["allow_patterns"])

    class TextEmbedding:
        def __init__(self, model_name, cache_dir, **kwargs):
            requests.append({"model": model_name, "cache_dir": cache_dir, **kwargs})
            write(cache_dir, "some/potion", ["model.onnx", "tokenizer.json"])

    monkeypatch.setattr(huggingface_hub, "snapshot_download", snapshot_download)
    monkeypatch.setattr(fastembed, "TextEmbedding", TextEmbedding)
    monkeypatch.setattr(local, "_hf_source", lambda name: "some/potion")
    return requests


def fetch(folder: Path, *models: str):
    return runner.invoke(app, ["fetch-models", *models, "--to", str(folder)])


def test_a_model_is_fetched_once_with_its_licence(downloads, tmp_path):
    folder = tmp_path / "models"
    result = fetch(folder, POTION)
    assert result.exit_code == 0, result.output
    answer = json.loads(result.stdout)
    assert answer["model"] == POTION
    assert {Path(name).name for name in answer["files"]} >= {
        "model.onnx",
        "tokenizer.json",
    }
    assert all((folder / name).is_file() for name in answer["files"])
    assert answer["bytes"] > 0
    model, licence = downloads
    assert model["lazy_load"] is True, "downloaded, not loaded"
    assert licence["repo_id"] == "some/potion"
    assert any("LICENSE" in pattern for pattern in licence["allow_patterns"])

    again = json.loads(fetch(folder, POTION).stdout)
    assert (again["files"], again["bytes"]) == ([], 0)


def test_fetching_ignores_the_offline_mode(downloads, tmp_path, monkeypatch):
    monkeypatch.setenv("DUCKDB_VECTORS_OFFLINE", "true")
    result = fetch(tmp_path / "models", POTION, GEMMA)
    assert result.exit_code == 0, result.output
    assert [item["model"] for item in json.loads(result.stdout)] == [POTION, GEMMA]
    assert not any(request.get("local_files_only") for request in downloads)


def test_a_model_with_a_named_onnx_file_downloads_only_that_file(downloads, tmp_path):
    result = fetch(tmp_path / "models", GEMMA)
    assert result.exit_code == 0, result.output
    (request,) = downloads
    patterns = request["allow_patterns"]
    assert "onnx/model_quantized.onnx" in patterns
    assert "onnx/model_quantized.onnx_data*" in patterns
    assert "onnx/*" not in patterns


def test_a_model_that_cannot_be_fetched_is_named(tmp_path, monkeypatch):
    import huggingface_hub

    def refuse(**_kwargs):
        raise OSError("no route to host")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", refuse)
    for model, message in [
        ("hashing", "nothing to fetch"),
        ("does-not-exist", "Unknown embedding backend"),
        (GEMMA, "no route to host"),
    ]:
        result = fetch(tmp_path / "models", model)
        assert result.exit_code == 1, result.output
        assert message in result.output
