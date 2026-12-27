"""Settings precedence: argument > env > manifest > default."""

from unittest import mock

import pytest

from duckdb_vectors.config import (
    DEFAULT_BACKEND,
    DEFAULT_DB_PATH,
    Settings,
    resolve_setting,
)
from duckdb_vectors.manifest import MANIFEST_NAME, load_manifest


def test_defaults_apply_when_nothing_set():
    with mock.patch.dict("os.environ", {}, clear=True):
        settings = Settings()
    assert settings.db_path == DEFAULT_DB_PATH
    assert settings.backend == DEFAULT_BACKEND


def test_environment_overrides_default():
    env = {
        "DUCKDB_VECTORS_DB_PATH": "/tmp/env.duckdb",
        "DUCKDB_VECTORS_BACKEND": "hashing",
    }
    with mock.patch.dict("os.environ", env, clear=True):
        settings = Settings()
    assert settings.db_path == "/tmp/env.duckdb"
    assert settings.backend == "hashing"


def test_constructor_overrides_environment():
    env = {
        "DUCKDB_VECTORS_DB_PATH": "/tmp/env.duckdb",
        "DUCKDB_VECTORS_BACKEND": "hashing",
    }
    with mock.patch.dict("os.environ", env, clear=True):
        settings = Settings(db_path="/tmp/explicit.duckdb", backend="fastembed")
    assert settings.db_path == "/tmp/explicit.duckdb"
    assert settings.backend == "fastembed"


def test_lock_timeout_defaults_to_ten_seconds():
    with mock.patch.dict("os.environ", {}, clear=True):
        settings = Settings()
    assert settings.lock_timeout == 10.0


def test_lock_timeout_reads_environment():
    env = {"DUCKDB_VECTORS_LOCK_TIMEOUT": "2.5"}
    with mock.patch.dict("os.environ", env, clear=True):
        settings = Settings()
    assert settings.lock_timeout == 2.5


def test_lock_timeout_argument_wins_over_environment():
    env = {"DUCKDB_VECTORS_LOCK_TIMEOUT": "2.5"}
    with mock.patch.dict("os.environ", env, clear=True):
        settings = Settings(lock_timeout=0.0)
    assert settings.lock_timeout == 0.0


def test_top_k_defaults_to_20(monkeypatch):
    monkeypatch.delenv("DUCKDB_VECTORS_TOP_K", raising=False)
    assert Settings().top_k == 20


def test_top_k_precedence_argument_over_environment(monkeypatch):
    monkeypatch.setenv("DUCKDB_VECTORS_TOP_K", "7")
    assert Settings().top_k == 7
    assert Settings(top_k=3).top_k == 3


def test_tagging_is_off_by_default(monkeypatch):
    monkeypatch.delenv("DUCKDB_VECTORS_PREFIX_FIELDS", raising=False)
    monkeypatch.delenv("DUCKDB_VECTORS_BM25", raising=False)
    settings = Settings()
    assert settings.prefix_fields == []
    assert settings.bm25 is False


def test_tag_fields_from_environment_and_argument(monkeypatch):
    monkeypatch.setenv("DUCKDB_VECTORS_PREFIX_FIELDS", "a: $.a; b: $.b.c")
    assert Settings().prefix_fields == ["a: $.a", "b: $.b.c"]
    assert Settings(prefix_fields=["x: $.x"]).prefix_fields == ["x: $.x"]


def test_malformed_tag_field_fails_when_settings_are_built():
    with pytest.raises(ValueError, match="expected 'label: \\$.path'"):
        Settings(prefix_fields=["no path here"])


def test_bm25_from_environment_and_argument(monkeypatch):
    monkeypatch.setenv("DUCKDB_VECTORS_BM25", "true")
    assert Settings().bm25 is True
    assert Settings(bm25=False).bm25 is False


MANIFEST_TEXT = """\
pages: docs
database: kb.duckdb
work: scratch
top_k: 5
embeddings: local:hashing
prefix:
  fields: ["context: $.context"]
suffix:
  fields: ["notes: $.notes"]
bm25: true
annotation:
  model: bedrock:model
  bedrock_region: eu-west-3
  anthropic_api_key: ${ANTHROPIC_API_KEY}
"""


@pytest.fixture
def manifest_file(tmp_path):
    file = tmp_path / ".duckdb-vectors.yaml"
    file.write_text(MANIFEST_TEXT)
    return file


def test_manifest_fills_what_nothing_else_sets(manifest_file):
    with mock.patch.dict("os.environ", {}, clear=True):
        settings = Settings(manifest=manifest_file)
    assert settings.db_path == str(manifest_file.parent / "kb.duckdb")
    assert settings.backend == "local:hashing"
    assert settings.top_k == 5
    assert settings.prefix_fields == ["context: $.context"]
    assert settings.suffix_fields == ["notes: $.notes"]
    assert settings.bm25 is True
    assert settings.work == manifest_file.parent / "scratch"


@pytest.mark.parametrize(
    ("key", "variable", "value", "expected"),
    [
        ("database", "DUCKDB_VECTORS_DATABASE", "/env.duckdb", "/env.duckdb"),
        ("embeddings", "DUCKDB_VECTORS_EMBEDDINGS", "hashing:64", "hashing:64"),
        ("top_k", "DUCKDB_VECTORS_TOP_K", "9", 9),
        ("bm25", "DUCKDB_VECTORS_BM25", "false", False),
        ("work", "DUCKDB_VECTORS_WORK", "/env-work", "/env-work"),
        ("pages", "DUCKDB_VECTORS_PAGES", "/env-pages", "/env-pages"),
        (
            "prefix_fields",
            "DUCKDB_VECTORS_PREFIX_FIELDS",
            "a: $.a;b: $.b",
            ["a: $.a", "b: $.b"],
        ),
        (
            "suffix_fields",
            "DUCKDB_VECTORS_SUFFIX_FIELDS",
            "n: $.notes",
            ["n: $.notes"],
        ),
        (
            "annotation_model",
            "DUCKDB_VECTORS_ANNOTATION_MODEL",
            "fake",
            "fake",
        ),
    ],
)
def test_flag_beats_environment_beats_manifest_beats_default(
    manifest_file, key, variable, value, expected
):
    manifest = load_manifest(manifest_file, env={})
    with mock.patch.dict("os.environ", {}, clear=True):
        assert resolve_setting(key, None, manifest).origin in ("manifest", "default")
        flagged = resolve_setting(key, "FLAG" if key != "top_k" else 3, manifest)
        assert flagged.origin == "flag"
        assert resolve_setting(key, None, None).origin == "default"
    with mock.patch.dict("os.environ", {variable: value}, clear=True):
        resolved = resolve_setting(key, None, manifest)
        assert resolved.origin == "environment"
        assert resolved.value == expected
        assert resolve_setting(key, None, None).value == expected


def test_manifest_origin_is_reported(manifest_file):
    manifest = load_manifest(manifest_file, env={})
    with mock.patch.dict("os.environ", {}, clear=True):
        assert resolve_setting("top_k", None, manifest).origin == "manifest"
        assert resolve_setting("annotation_model", None, manifest).value == (
            "bedrock:model"
        )
        sparse = load_manifest(manifest_file.parent, env={})
        sparse._explicit = frozenset()
        assert resolve_setting("top_k", None, sparse).origin == "default"


def test_deprecated_variables_still_work():
    env = {
        "DUCKDB_VECTORS_DB_PATH": "/old.duckdb",
        "DUCKDB_VECTORS_BACKEND": "hashing:32",
    }
    with mock.patch.dict("os.environ", env, clear=True):
        settings = Settings()
    assert settings.db_path == "/old.duckdb"
    assert settings.backend == "hashing:32"
    env["DUCKDB_VECTORS_DATABASE"] = "/new.duckdb"
    env["DUCKDB_VECTORS_EMBEDDINGS"] = "hashing:64"
    with mock.patch.dict("os.environ", env, clear=True):
        settings = Settings()
    assert settings.db_path == "/new.duckdb"
    assert settings.backend == "hashing:64"


def test_embeddings_argument_is_the_backend_argument():
    with mock.patch.dict("os.environ", {}, clear=True):
        assert Settings(embeddings="hashing").backend == "hashing"
        assert Settings(embeddings="hashing").embeddings == "hashing"


def test_settings_without_manifest_has_no_side_effect(tmp_path, monkeypatch):
    (tmp_path / ".duckdb-vectors.yaml").write_text("top_k: 3\n")
    monkeypatch.chdir(tmp_path)
    with mock.patch.dict("os.environ", {}, clear=True):
        settings = Settings()
    assert settings.top_k == 20
    assert settings.manifest is None
    assert settings.embedder_attributes == {}


def test_only_the_active_provider_attributes_reach_the_backend(tmp_path):
    file = tmp_path / ".duckdb-vectors.yaml"
    file.write_text(
        "embeddings:\n"
        "  model: bedrock:titan\n"
        "  bedrock_region: eu-west-3\n"
        "  huggingface_token: ${HF_TOKEN}\n"
    )
    with mock.patch.dict("os.environ", {}, clear=True):
        settings = Settings(manifest=file)
        assert settings.embedder_attributes == {"region": "eu-west-3"}
        overridden = Settings(manifest=file, embeddings="local:hashing")
        assert overridden.embedder_attributes == {}


def test_drop_repeated_lines_is_on_unless_a_flag_variable_or_manifest_says_no(
    tmp_path,
):
    path = tmp_path / MANIFEST_NAME
    path.write_text("version: 1\nchunking:\n  drop_repeated_lines: false\n")
    manifest = load_manifest(path, env={})
    with mock.patch.dict("os.environ", {}, clear=True):
        assert resolve_setting("drop_repeated_lines").model_dump() == {
            "value": True,
            "origin": "default",
        }
        assert resolve_setting("drop_repeated_lines", None, manifest).model_dump() == {
            "value": False,
            "origin": "manifest",
        }
        assert resolve_setting("drop_repeated_lines", True, manifest).value is True
    variable = "DUCKDB_VECTORS_DROP_REPEATED_LINES"
    for raw, expected in (("false", False), ("0", False), ("TRUE", True)):
        with mock.patch.dict("os.environ", {variable: raw}, clear=True):
            resolved = resolve_setting("drop_repeated_lines", None, manifest)
            assert (resolved.value, resolved.origin) == (expected, "environment")


def test_a_wrong_drop_repeated_lines_variable_fails():
    variable = "DUCKDB_VECTORS_DROP_REPEATED_LINES"
    with mock.patch.dict("os.environ", {variable: "sometimes"}, clear=True):
        with pytest.raises(ValueError, match=variable):
            resolve_setting("drop_repeated_lines")


def test_models_folder_and_offline_come_from_the_manifest(tmp_path):
    file = tmp_path / ".duckdb-vectors.yaml"
    file.write_text("embeddings:\n  models_folder: models\n  offline: true\n")
    with mock.patch.dict("os.environ", {}, clear=True):
        settings = Settings(manifest=file)
    assert settings.embedder_attributes == {
        "models_folder": str((tmp_path / "models").resolve()),
        "offline": "true",
    }


def test_models_folder_and_offline_environment_beats_manifest(tmp_path):
    file = tmp_path / ".duckdb-vectors.yaml"
    file.write_text("embeddings:\n  models_folder: models\n  offline: true\n")
    env = {
        "DUCKDB_VECTORS_MODELS_FOLDER": "/opt/models",
        "DUCKDB_VECTORS_OFFLINE": "no",
    }
    with mock.patch.dict("os.environ", env, clear=True):
        settings = Settings(manifest=file)
        assert resolve_setting("offline", None, settings.manifest).value is False
    assert settings.embedder_attributes == {"models_folder": "/opt/models"}


def test_offline_is_off_and_no_folder_by_default():
    with mock.patch.dict("os.environ", {}, clear=True):
        assert resolve_setting("offline").value is False
        assert resolve_setting("models_folder").value is None
        assert Settings().embedder_attributes == {}


def test_an_unclear_offline_value_is_refused():
    with mock.patch.dict("os.environ", {"DUCKDB_VECTORS_OFFLINE": "maybe"}):
        with pytest.raises(ValueError, match="DUCKDB_VECTORS_OFFLINE"):
            resolve_setting("offline")


def test_bundled_models_are_a_default_below_the_manifest(tmp_path, monkeypatch):
    from duckdb_vectors import config
    from duckdb_vectors.embedders.base import ModelLocation

    monkeypatch.setattr(config, "SETTING_KEYS", dict(config.SETTING_KEYS))
    config.use_bundled_models(tmp_path / "bundled")
    with mock.patch.dict("os.environ", {}, clear=True):
        assert ModelLocation.resolve() == ModelLocation(
            folder=str(tmp_path / "bundled"), offline=True
        )
        plain = tmp_path / "plain.yaml"
        plain.write_text("top_k: 3\n")
        assert Settings(manifest=plain).embedder_attributes == {
            "models_folder": str(tmp_path / "bundled"),
            "offline": "true",
        }
        online = tmp_path / "online.yaml"
        online.write_text("embeddings:\n  offline: false\n")
        assert Settings(manifest=online).embedder_attributes == {
            "models_folder": str(tmp_path / "bundled")
        }
    with mock.patch.dict("os.environ", {"DUCKDB_VECTORS_OFFLINE": "false"}):
        assert ModelLocation.resolve().offline is False


@pytest.mark.requirement("176-agentic-memory", "FR-008")
def test_the_memory_folder_follows_the_pages(tmp_path):
    from duckdb_vectors.manifest import MANIFEST_NAME

    assert Settings().memory_folder is None
    (tmp_path / MANIFEST_NAME).write_text("pages: docs\nmemory: {folder: notes}\n")
    settings = Settings(manifest=tmp_path)
    assert settings.memory_folder == (tmp_path / "docs" / "notes").resolve()
