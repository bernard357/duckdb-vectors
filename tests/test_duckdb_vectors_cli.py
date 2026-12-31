"""CLI smoke tests for index / report / search via CliRunner."""

import contextlib
import importlib.metadata
import io
import json
import os
import re
import shutil
import socket
import subprocess
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from duckdb_vectors.cli import app, main

# Plain, wide output: on CI Rich colours and wraps errors, which splits "--force".
runner = CliRunner(env={"NO_COLOR": "1", "COLUMNS": "200", "TERM": "dumb"})

DOC = "# Title\n\nDuckDB is an in-process analytical database.\n"


def test_index_names_skipped_files_in_the_json_report(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "intro.md").write_text(DOC)
    big = docs / "big.md"
    big.write_text("x" * (5 * 1024 * 1024 + 1))
    db = str(tmp_path / "cli.duckdb")
    indexed = runner.invoke(
        app, ["index", str(docs), "--db", db, "--backend", "hashing"]
    )
    assert indexed.exit_code == 0, indexed.output
    report = json.loads(indexed.output)
    assert report["skipped"] == {"too_large": 1}
    assert report["skipped_files"] == [
        {"path": "big.md", "size": big.stat().st_size, "reason": "too_large"}
    ]


def test_index_report_search_flow_defaults_to_json(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "intro.md").write_text(DOC)
    db = str(tmp_path / "cli.duckdb")

    # No --output flag: every verb emits JSON by default.
    indexed = runner.invoke(
        app, ["index", str(docs), "--db", db, "--backend", "hashing"]
    )
    assert indexed.exit_code == 0, indexed.output
    assert json.loads(indexed.output)["chunks"] >= 1

    reported = runner.invoke(app, ["report", "--db", db, "--backend", "hashing"])
    assert reported.exit_code == 0, reported.output
    assert json.loads(reported.output)["chunks"] >= 1

    searched = runner.invoke(
        app,
        ["search", "analytical database", "--db", db, "--backend", "hashing"],
    )
    assert searched.exit_code == 0, searched.output
    hits = json.loads(searched.output)
    # search emits full SearchResult dumps: the chunk is nested under "chunk".
    assert hits and hits[0]["chunk"]["locator"] == "file://intro.md"
    assert hits[0]["fragment"] == "intro#1"

    fetched = runner.invoke(app, ["get", "intro#1", "--db", db, "--backend", "hashing"])
    assert fetched.exit_code == 0, fetched.output
    # get prints numbered text by default; the structured form is opt-in.
    assert fetched.output.startswith("     1  DuckDB is an in-process")
    structured = runner.invoke(
        app,
        ["get", "intro#1", "--db", db, "--backend", "hashing", "--format", "json"],
    )
    payload = json.loads(structured.output)
    assert payload["fragment"] == "intro#1"
    assert payload["locator"] == "file://intro.md"

    missing = runner.invoke(
        app, ["get", "intro#99", "--db", db, "--backend", "hashing"]
    )
    assert missing.exit_code == 2
    unknown = runner.invoke(
        app, ["get", "introo#1", "--db", db, "--backend", "hashing"]
    )
    assert unknown.exit_code == 2


def _documents(db: str) -> list[str]:
    """The documents of the database, from the hidden `report` command."""
    result = runner.invoke(app, ["report", "--db", db, "--backend", "hashing"])
    assert result.exit_code == 0, result.output
    return json.loads(result.output)["documents"]


@pytest.mark.parametrize(
    ("target", "message"),
    [("away", "does not exist"), ("docs/intro.md", "is not a folder")],
)
@pytest.mark.parametrize("command", ["index", "mcp"])
def test_indexing_a_path_that_is_no_folder_fails_and_keeps_the_index(
    tmp_path, command, target, message
):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "intro.md").write_text(DOC)
    db = str(tmp_path / "cli.duckdb")
    options = ["--db", db, "--backend", "hashing"]
    runner.invoke(app, ["index", str(docs), *options])
    path = str(tmp_path / target)
    arguments = [path] if command == "index" else ["--index", path, "--foreground"]

    result = runner.invoke(app, [command, *arguments, *options])

    assert result.exit_code == 2, result.output
    assert message in " ".join(result.output.replace("│", " ").split())
    assert _documents(db) == ["file://intro.md"]


def test_indexing_the_missing_pages_of_a_manifest_fails_and_keeps_the_index(
    tmp_path,
):
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "intro.md").write_text(DOC)
    db = str(tmp_path / "kb.duckdb")
    manifest = tmp_path / "kb.yaml"
    manifest.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "pages": str(pages),
                "database": db,
                "embeddings": {"model": "hashing"},
            }
        )
    )
    indexed = runner.invoke(app, ["--manifest", str(manifest), "index"])
    assert indexed.exit_code == 0, indexed.output
    pages.rename(tmp_path / "away")

    result = runner.invoke(app, ["--manifest", str(manifest), "index"])

    assert result.exit_code == 2, result.output
    assert _documents(db) == ["file://intro.md"]


def test_indexing_a_missing_folder_creates_no_database(tmp_path):
    db = tmp_path / "new.duckdb"
    result = runner.invoke(
        app, ["index", str(tmp_path / "away"), "--db", str(db), "--backend", "hashing"]
    )
    assert result.exit_code == 2, result.output
    assert not db.exists()


def test_index_refuses_to_empty_the_index_without_the_flag(
    tmp_path, monkeypatch, capsys
):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "intro.md").write_text(DOC)
    db = str(tmp_path / "cli.duckdb")
    arguments = ["index", str(docs), "--db", db, "--backend", "hashing"]
    runner.invoke(app, arguments)
    (docs / "intro.md").unlink()

    monkeypatch.setattr("sys.argv", ["duckdb-vectors", *arguments])
    with pytest.raises(SystemExit) as stopped:
        main()
    assert stopped.value.code == 1
    assert "--allow-empty" in capsys.readouterr().err
    assert _documents(db) == ["file://intro.md"]

    allowed = runner.invoke(app, [*arguments, "--allow-empty"])
    assert allowed.exit_code == 0, allowed.output
    assert _documents(db) == []


def test_output_yaml(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "intro.md").write_text(DOC)
    db = str(tmp_path / "cli.duckdb")
    runner.invoke(app, ["index", str(docs), "--db", db, "--backend", "hashing"])

    reported = runner.invoke(
        app, ["report", "--db", db, "--backend", "hashing", "--output", "yaml"]
    )
    assert reported.exit_code == 0, reported.output
    payload = yaml.safe_load(reported.output)
    assert payload["backend"] == "hashing"
    assert payload["chunks"] >= 1


def test_invalid_output_value_errors(tmp_path):
    db = str(tmp_path / "cli.duckdb")
    result = runner.invoke(
        app, ["report", "--db", db, "--backend", "hashing", "--output", "toml"]
    )
    assert result.exit_code != 0


def test_version_flag_prints_tag_version():
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0, result.output
    assert result.output.strip() == importlib.metadata.version("duckdb-vectors")


def test_version_flag_fallback_when_metadata_missing(monkeypatch):
    def raise_not_found(name):
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr("importlib.metadata.version", raise_not_found)
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0, result.output
    assert "0.0.0+unknown" in result.output


def test_the_dv_alias_prints_the_same_version_as_the_long_name():
    short = subprocess.run(
        ["dv", "--version"], capture_output=True, text=True, check=False
    )
    long = subprocess.run(
        ["duckdb-vectors", "--version"], capture_output=True, text=True, check=False
    )
    assert long.returncode == 0, long.stderr
    assert short.returncode == 0, short.stderr
    assert short.stdout == long.stdout


def test_search_defaults_to_twenty_results_and_top_k_overrides(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    for i in range(25):
        (docs / f"page{i}.md").write_text(f"# Page {i}\n\nshared words number{i}\n")
    db = str(tmp_path / "idx.duckdb")
    runner.invoke(app, ["index", str(docs), "--db", db, "--backend", "hashing"])
    args = ["search", "shared words", "--db", db, "--backend", "hashing"]
    assert len(json.loads(runner.invoke(app, args).output)) == 20
    limited = runner.invoke(app, [*args, "--top-k", "3"])
    assert len(json.loads(limited.output)) == 3


@pytest.fixture
def labelled(tmp_path):
    """The arguments that search an index of two pages with topics."""
    docs = tmp_path / "docs"
    docs.mkdir()
    for name, topic in (("restart", "Runbooks"), ("invoice", "Billing")):
        page = f"---\ntopics: [{topic}]\n---\n# {name}\n\nshared words {name}\n"
        (docs / f"{name}.md").write_text(page)
    base = ["--database", str(tmp_path / "idx.duckdb"), "--embeddings", "hashing"]
    indexed = runner.invoke(app, ["index", str(docs), *base])
    assert indexed.exit_code == 0, indexed.output
    return ["search", "shared words", *base]


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ('{"topics": "Runbooks"}', {"file://restart.md"}),
        ('{"topics": {"in": ["Billing"]}}', {"file://invoice.md"}),
        ('{"topics": {"eq": "Legal"}}', set()),
        ('{"locator": {"eq": "restart.md"}}', {"file://restart.md"}),
        ('{"title": {"prefix": "inv"}}', {"file://invoice.md"}),
    ],
)
def test_search_keeps_the_passages_that_match_the_filter(labelled, given, expected):
    everything = json.loads(runner.invoke(app, labelled).output)
    assert len(everything) == 2
    found = runner.invoke(app, [*labelled, "--filter", given])
    assert found.exit_code == 0, found.output
    hits = json.loads(found.output)
    assert {hit["chunk"]["locator"] for hit in hits} == expected


@pytest.mark.parametrize(
    ("given", "reason"),
    [
        ('{"topics": ', "not valid JSON"),
        ("{topics: Runbooks}", "not valid JSON"),
        ('["topics"]', "JSON object"),
        ("null", "JSON object"),
        ("{}", "cannot be empty"),
        ('{"topcis": "Runbooks"}', "unknown attribute 'topcis'"),
        ('{"topics": {"like": "Run"}}', "unknown operator(s) like"),
        ('{"cluster_group": {"eq": "corpus/1"}}', "there is no group yet"),
    ],
)
def test_search_refuses_a_filter_with_the_reason(labelled, given, reason):
    refused = runner.invoke(app, [*labelled, "--filter", given])
    assert refused.exit_code == 2, refused.output
    assert "--filter" in refused.output
    assert reason in refused.output


CLI_PAGE = Path(__file__).parent.parent / "documentation" / "cli-reference.md"


def _filter_example(language: str) -> str:
    """The command with ``--filter`` in a code block of the CLI reference."""
    blocks = re.findall(rf"```{language}\n(.*?)```", CLI_PAGE.read_text("utf-8"), re.S)
    (command,) = [block.strip() for block in blocks if "--filter" in block]
    return command.removeprefix("$ ")


@pytest.mark.parametrize(
    ("shell", "language", "works"),
    [
        ("sh", "shell", True),
        # PowerShell 7.3 and later.
        ("pwsh", "shell", True),
        # Windows PowerShell 5.1, which removes the inner double quotes.
        ("powershell", "powershell", True),
        ("powershell", "shell", False),
    ],
)
def test_the_filter_examples_work_in_their_shell(tmp_path, shell, language, works):
    windows = os.name == "nt"
    # The Windows runner of the CI has both PowerShell: there, a missing one fails.
    required = windows and shell != "sh" and "CI" in os.environ
    if (shutil.which(shell) is None and not required) or (windows and shell == "sh"):
        pytest.skip(f"no {shell} here")
    (tmp_path / ".duckdb-vectors.yaml").write_text("version: 1\nembeddings: hashing\n")
    for name, topic in (("restart", "Runbooks"), ("invoice", "Billing")):
        page = f"---\ntopics: [{topic}]\n---\n# {name}\n\nhow do I restart it\n"
        (tmp_path / f"{name}.md").write_text(page)
    subprocess.run(["duckdb-vectors", "index", "."], cwd=tmp_path, check=True)
    # A file, so that no other layer of quotes changes the example.
    script = tmp_path / ("example.sh" if shell == "sh" else "example.ps1")
    ending = "" if shell == "sh" else "\nexit $LASTEXITCODE"
    script.write_text(_filter_example(language) + ending + "\n")
    options = [] if shell == "sh" else ["-NoProfile", "-ExecutionPolicy", "Bypass"]
    options += [] if shell == "sh" else ["-File"]
    done = subprocess.run(
        [shell, *options, str(script)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if works:
        assert done.returncode == 0, done.stderr
        hits = json.loads(done.stdout)
        assert [hit["chunk"]["locator"] for hit in hits] == ["file://restart.md"]
    else:
        assert done.returncode == 2
        assert "not valid JSON" in done.stderr


def test_index_with_tag_fields_shows_the_projection_in_the_report(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("---\nproduct: Atlas\n---\n# A\n\nbody text\n")
    db = str(tmp_path / "idx.duckdb")
    base = ["--db", db, "--backend", "hashing"]
    indexed = runner.invoke(
        app, ["index", str(docs), *base, "--prefix-field", "product: $.product"]
    )
    assert indexed.exit_code == 0, indexed.output
    plain = json.loads(runner.invoke(app, ["report", *base]).output)
    assert plain["prefix_fields"] == []
    env = {"DUCKDB_VECTORS_PREFIX_FIELDS": "product: $.product"}
    tagged = runner.invoke(app, ["report", *base], env=env)
    assert json.loads(tagged.output)["prefix_fields"] == ["product: $.product"]
    bad = runner.invoke(app, ["index", str(docs), *base, "--prefix-field", "nonsense"])
    assert bad.exit_code != 0


def test_index_bm25_flag_makes_tags_searchable_by_keyword(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("---\nproduct: Zyxwv\n---\n# A\n\nplain words here\n")
    base = ["--db", str(tmp_path / "idx.duckdb"), "--backend", "hashing"]
    tag = ["--prefix-field", "product: $.product"]
    done = runner.invoke(app, ["index", str(docs), *base, *tag, "--bm25"])
    assert done.exit_code == 0, done.output
    hits = json.loads(runner.invoke(app, ["search", "zyxwv", *base]).output)
    assert hits[0]["text_rank"] == 1


@pytest.mark.parametrize(
    "args",
    [
        ["--tag-field", "product: $.product"],
        ["--tag-bm25"],
    ],
)
def test_the_old_tag_flags_are_unknown(tmp_path, args):
    docs = tmp_path / "docs"
    docs.mkdir()
    base = ["--db", str(tmp_path / "idx.duckdb"), "--backend", "hashing"]
    result = runner.invoke(app, ["index", str(docs), *base, *args])
    assert result.exit_code == 2
    assert "No such option" in result.output


def _knowledge_base(tmp_path, extra=""):
    base = tmp_path / "kb"
    (base / "pages" / "deep").mkdir(parents=True)
    (base / "pages" / "intro.md").write_text(DOC)
    (base / ".duckdb-vectors.yaml").write_text(
        f"pages: pages\nembeddings: local:hashing\n{extra}"
    )
    return base


def test_init_writes_a_manifest_and_refuses_a_second_run(tmp_path):
    first = runner.invoke(app, ["init", str(tmp_path)])
    assert first.exit_code == 0, first.output
    written = tmp_path / ".duckdb-vectors.yaml"
    text = written.read_text()
    assert "$schema=" in text and "pages: ." in text and "# annotation:" in text
    assert "gitignore" in first.output
    from duckdb_vectors.manifest import load_manifest

    assert load_manifest(written).database.endswith("vectors.duckdb")
    second = runner.invoke(app, ["init", str(tmp_path)])
    assert second.exit_code == 2 and "--force" in second.output
    assert runner.invoke(app, ["init", str(tmp_path), "--force"]).exit_code == 0


def test_init_writes_beside_the_folder_of_the_pages(tmp_path, monkeypatch):
    pages = tmp_path / "my pages"
    pages.mkdir()
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "--pages", str(pages)])
    assert result.exit_code == 0, result.output
    manifest = yaml.safe_load((tmp_path / ".duckdb-vectors.yaml").read_text("utf-8"))
    assert manifest["pages"] == "my pages"
    missing = runner.invoke(app, ["init", "--pages", "nowhere", "--force"])
    assert missing.exit_code == 2


def test_init_prefills_the_tags_found_in_sidematter_files(tmp_path):
    (tmp_path / "a.md").write_text("# A\n")
    (tmp_path / "a.md.sidematter.yaml").write_text(
        "sections:\n  a:\n    context: about a\n"
    )
    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0
    text = (tmp_path / ".duckdb-vectors.yaml").read_text()
    assert '- "context: $.context"' in text


@pytest.mark.parametrize(
    "entry", ["context: about a", "retrieval:\n      context: about a"]
)
def test_init_proposes_the_context_key_for_new_and_legacy_files(tmp_path, entry):
    (tmp_path / "a.md").write_text("# A\n")
    (tmp_path / "a.md.sidematter.yaml").write_text(f"sections:\n  a:\n    {entry}\n")
    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0
    text = (tmp_path / ".duckdb-vectors.yaml").read_text()
    assert '- "context: $.context"' in text and "retrieval.context" not in text


def test_init_names_every_prompt_and_its_reference_file(tmp_path):
    from duckdb_vectors.generation.prompts import PROMPTS
    from duckdb_vectors.manifest import load_manifest

    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0
    written = tmp_path / ".duckdb-vectors.yaml"
    text = written.read_text()
    assert "\n# prompts:\n" in text and "\nprompts:" not in text
    for key, entry in PROMPTS.items():
        line = f"#   {key}: {entry.file()}  # {entry.label}"
        assert line in text and entry.file().is_file()
        assert load_manifest(written, env={}).prompts.value(key) is None


def test_an_uncommented_prompt_line_runs_the_packaged_prompt(tmp_path):
    from duckdb_vectors.cli._common import manifest_prompt
    from duckdb_vectors.generation.prompts import PROMPTS
    from duckdb_vectors.manifest import load_manifest

    assert runner.invoke(app, ["init", str(tmp_path)]).exit_code == 0
    written = tmp_path / ".duckdb-vectors.yaml"
    text = written.read_text()
    text = text.replace("# prompts:", "prompts:").replace("#   judge-", "  judge-")
    written.write_text(text)
    manifest = load_manifest(written, env={})
    entry = PROMPTS["judge-passage-relevance"]
    assert manifest.prompts.value(entry.key) == str(entry.file())
    prompt = manifest_prompt(manifest, entry.key)
    assert prompt == entry.default() and prompt.label == "relevance-judge.v1"


@pytest.mark.parametrize(
    "broken", [b"date: 2026-13-45\n", b"owner: [\n", b"owner: \xe9\n"]
)
def test_init_ignores_a_sidematter_file_that_cannot_be_read(tmp_path, broken):
    (tmp_path / "a.md.sidematter.yaml").write_bytes(broken)
    (tmp_path / "b.md.sidematter.yaml").write_text("sections: {b: {notes: One.}}\n")
    result = runner.invoke(app, ["init", str(tmp_path)])
    assert result.exit_code == 0, result.output
    text = (tmp_path / ".duckdb-vectors.yaml").read_text(encoding="utf-8")
    assert '    - "notes: $.notes"' in text.splitlines()


def test_config_reports_the_origin_of_each_value_and_the_active_provider(
    tmp_path, monkeypatch
):
    base = _knowledge_base(
        tmp_path,
        "top_k: 5\nannotation:\n  model: bedrock:m\n  bedrock_region: eu-west-3\n"
        "  anthropic_api_key: ${ANTHROPIC_API_KEY}\n",
    )
    monkeypatch.setenv("DUCKDB_VECTORS_TOP_K", "3")
    result = runner.invoke(app, ["--manifest", str(base), "config", "--output", "yaml"])
    assert result.exit_code == 0, result.output
    payload = yaml.safe_load(result.output)
    assert payload["manifest"] == str((base / ".duckdb-vectors.yaml").resolve())
    assert payload["settings"]["top_k"] == {"value": 3, "origin": "environment"}
    assert payload["settings"]["pages"]["origin"] == "manifest"
    assert payload["settings"]["work"]["origin"] == "default"
    assert payload["providers"]["annotation"]["attributes"] == {"region": "eu-west-3"}
    assert payload["providers"]["embeddings"]["provider"] == "local"


def test_config_schema_prints_the_json_schema():
    result = runner.invoke(app, ["config", "--schema"])
    assert result.exit_code == 0
    schema = json.loads(result.output)
    assert schema["additionalProperties"] is False
    assert {
        "pages",
        "embeddings",
        "prefix",
        "suffix",
        "bm25",
        "annotation",
        "batch",
    } <= set(schema["properties"])


def test_status_holds_every_field_report_had_and_report_still_answers(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "intro.md").write_text(DOC)
    db = str(tmp_path / "cli.duckdb")
    runner.invoke(
        app, ["index", str(docs), "--database", db, "--embeddings", "hashing"]
    )
    args = ["--database", db, "--embeddings", "hashing"]
    status = json.loads(runner.invoke(app, ["status", "--documents", *args]).output)
    old = json.loads(runner.invoke(app, ["report", *args]).output)
    block = status["database"]
    assert block["path"] == old["db_path"] and block["embeddings"] == old["backend"]
    assert block["dimensions"] == old["dimensions"] and block["chunks"] == old["chunks"]
    assert (
        block["prefix_fields"] == old["prefix_fields"]
        and block["documents"] == old["documents"]
    )
    assert status["next"] == f"duckdb-vectors init --pages {docs}"
    assert "Search is ready" in status["ready"]


def test_status_without_a_database_says_to_index_and_creates_nothing(tmp_path):
    base = _knowledge_base(tmp_path)
    result = runner.invoke(app, ["--manifest", str(base), "status"])
    assert result.exit_code == 0, result.output
    status = json.loads(result.output)
    assert status["database"]["exists"] is False
    assert "chunks" not in status["database"]
    assert status["next"] == "duckdb-vectors index"
    assert not (base / "vectors.duckdb").exists()


def test_offline_search_without_the_model_says_how_to_fetch_it(tmp_path, monkeypatch):
    models = tmp_path / "models"
    models.mkdir()
    monkeypatch.setenv("DUCKDB_VECTORS_MODELS_FOLDER", str(models))
    monkeypatch.setenv("DUCKDB_VECTORS_OFFLINE", "true")

    def refuse(_socket, address):
        raise AssertionError(f"a connection to {address} was attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["duckdb-vectors", "search", "hello"])
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr), pytest.raises(SystemExit) as stop:
        main()
    assert stop.value.code == 1
    message = stderr.getvalue()
    assert "is not in the model folder" in message and "fetch-models" in message
    assert str(models) in message


def test_index_and_search_use_the_manifest_found_by_walking_up(tmp_path, monkeypatch):
    base = _knowledge_base(tmp_path)
    monkeypatch.chdir(base / "pages" / "deep")
    indexed = runner.invoke(app, ["index"])
    assert indexed.exit_code == 0, indexed.output
    assert json.loads(indexed.output)["chunks"] >= 1
    assert (base / "vectors.duckdb").exists()
    hits = json.loads(runner.invoke(app, ["search", "analytical database"]).output)
    assert hits and hits[0]["chunk"]["locator"] == "file://intro.md"


def test_index_without_folder_or_manifest_is_a_usage_error(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["index"])
    assert result.exit_code == 2 and "FOLDER" in result.output


def test_the_manifest_flag_overrides_the_walk_up_and_a_missing_one_fails(tmp_path):
    result = runner.invoke(app, ["--manifest", str(tmp_path / "nope"), "status"])
    assert result.exit_code == 2 and "not found" in result.output


def test_environment_overrides_the_manifest_and_a_flag_overrides_both(
    tmp_path, monkeypatch
):
    base = _knowledge_base(tmp_path, "top_k: 1\n")
    runner.invoke(app, ["--manifest", str(base), "index"])
    (base / "pages" / "second.md").write_text("# Two\n\nAnalytical database two.\n")
    runner.invoke(app, ["--manifest", str(base), "index"])
    base_args = ["--manifest", str(base), "search", "analytical database"]
    assert len(json.loads(runner.invoke(app, base_args).output)) == 1
    monkeypatch.setenv("DUCKDB_VECTORS_TOP_K", "2")
    assert len(json.loads(runner.invoke(app, base_args).output)) == 2
    flagged = runner.invoke(app, [*base_args, "--top-k", "1"])
    assert len(json.loads(flagged.output)) == 1


def test_mcp_with_a_manifest_passes_resolved_settings_to_run_stdio(
    tmp_path, monkeypatch
):
    base = _knowledge_base(tmp_path, "top_k: 4\n")
    seen = {}

    def fake_run(settings, index_folder=None, foreground=False, **kwargs):
        seen.update(settings=settings, index=index_folder)

    monkeypatch.setattr("duckdb_vectors.mcp_server.run_stdio", fake_run)
    result = runner.invoke(app, ["--manifest", str(base), "mcp"])
    assert result.exit_code == 0, result.output
    settings = seen["settings"]
    assert settings.backend == "local:hashing" and settings.top_k == 4
    assert settings.db_path == str((base / "vectors.duckdb").resolve())


@pytest.mark.parametrize(("flags", "expected"), [([], False), (["--foreground"], True)])
def test_mcp_indexes_in_the_background_unless_foreground(
    tmp_path, monkeypatch, flags, expected
):
    seen = {}
    docs = str(tmp_path)

    def fake_run(settings, index_folder=None, foreground=False, **kwargs):
        seen.update(index=index_folder, foreground=foreground)

    monkeypatch.setattr("duckdb_vectors.mcp_server.run_stdio", fake_run)
    result = runner.invoke(
        app,
        ["mcp", "--database", str(tmp_path / "v.duckdb"), "--index", docs, *flags],
    )
    assert result.exit_code == 0, result.output
    assert seen == {"index": docs, "foreground": expected}


def test_mcp_with_a_manifest_configures_its_pages_for_the_index_tool(
    tmp_path, monkeypatch
):
    base = _knowledge_base(tmp_path)
    seen = {}

    def fake_run(settings, **kwargs):
        seen.update(kwargs, settings=settings)

    monkeypatch.setattr("duckdb_vectors.mcp_server.run_stdio", fake_run)
    result = runner.invoke(app, ["--manifest", str(base), "mcp"])
    assert result.exit_code == 0, result.output
    assert seen["index_folder"] is None
    assert seen["pages"] == str((base / "pages").resolve())
    assert seen["recursive"] is True
    assert seen["chunker"] is not None
    excluded = set(seen["exclude"])
    assert (base / ".duckdb-vectors.yaml").resolve() in excluded
    assert Path(seen["settings"].db_path).resolve() in excluded


def test_mcp_without_manifest_nor_index_has_no_pages(tmp_path, monkeypatch):
    seen = {}

    def fake_run(settings, **kwargs):
        seen.update(kwargs)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("duckdb_vectors.mcp_server.run_stdio", fake_run)
    result = runner.invoke(app, ["mcp", "--database", str(tmp_path / "v.duckdb")])
    assert result.exit_code == 0, result.output
    assert seen["index_folder"] is None and seen["pages"] is None
    assert seen["recursive"] is True


@pytest.mark.parametrize("flags,files", [([], 2), (["--no-recursive"], 1)])
def test_index_covers_sub_folders_unless_told_otherwise(
    tmp_path, monkeypatch, flags, files
):
    monkeypatch.chdir(tmp_path)
    nested = tmp_path / "docs" / "sub" / "deep"
    nested.mkdir(parents=True)
    (tmp_path / "docs" / "top.md").write_text("# Top\n\ntext\n", encoding="utf-8")
    (nested / "low.md").write_text("# Low\n\ntext\n", encoding="utf-8")
    base = ["--database", str(tmp_path / "v.duckdb"), "--embeddings", "hashing"]
    result = runner.invoke(app, ["index", "docs", *base, *flags])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["files"] == files


def test_config_shows_the_recursive_default(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["config"])
    assert json.loads(result.stdout)["settings"]["recursive"] == {
        "value": True,
        "origin": "default",
    }


def test_mcp_recursive_flag_wins_over_the_manifest(tmp_path, monkeypatch):
    base = _knowledge_base(tmp_path)
    seen = {}

    def fake_run(settings, **kwargs):
        seen.update(kwargs)

    monkeypatch.setattr("duckdb_vectors.mcp_server.run_stdio", fake_run)
    args = ["--manifest", str(base), "mcp", "--index", "docs", "--no-recursive"]
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    assert seen["index_folder"] == "docs" and seen["pages"] == "docs"
    assert seen["recursive"] is False


KIM = (
    Path(__file__).resolve().parent.parent
    / "fixtures"
    / "pdf"
    / "20121128-(kim)-Top11ThingsToKnowAboutDevOps.pdf"
)
FOOTER = "v1.0 - www.itrevolution.com"


def _footer_hits(tmp_path, args, env=None):
    """Index the Kim PDF with ``args`` and count the hits that carry its footer."""
    docs = tmp_path / "docs"
    docs.mkdir(exist_ok=True)
    (docs / KIM.name).write_bytes(KIM.read_bytes())
    base = ["--database", str(tmp_path / "idx.duckdb"), "--embeddings", "hashing"]
    done = runner.invoke(app, ["index", str(docs), *base, *args], env=env)
    assert done.exit_code == 0, done.output
    found = runner.invoke(app, ["search", FOOTER, *base, "--top-k", "50"])
    return sum(FOOTER in hit["chunk"]["text"] for hit in json.loads(found.output))


@pytest.mark.slow
@pytest.mark.parametrize(
    ("args", "env", "hits"),
    [
        ([], None, 0),
        (["--keep-repeated-lines"], None, 22),
        ([], {"DUCKDB_VECTORS_DROP_REPEATED_LINES": "false"}, 22),
        (
            ["--drop-repeated-lines"],
            {"DUCKDB_VECTORS_DROP_REPEATED_LINES": "false"},
            0,
        ),
    ],
)
def test_index_drops_repeated_pdf_lines_unless_told_to_keep_them(
    tmp_path, args, env, hits
):
    assert _footer_hits(tmp_path, args, env) == hits


def test_annotate_reads_pdf_pages_as_index_does(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / KIM.name).write_bytes(KIM.read_bytes())
    (docs / ".topics.yaml").write_text(
        "version: 1\ntopics:\n  - id: site\n    label: www.itrevolution.com\n"
        "    description: The site named in the footer.\n"
    )
    manifest = tmp_path / ".duckdb-vectors.yaml"
    manifest.write_text("version: 1\npages: docs\n")
    sidematter = docs / f"{KIM.name}.sidematter.yaml"

    def pages(*args):
        done = runner.invoke(
            app, ["--manifest", str(manifest), "annotate", "--no-context", *args]
        )
        assert done.exit_code == 0, done.output
        if not sidematter.exists():
            return {}
        return (yaml.safe_load(sidematter.read_text()) or {}).get("pages") or {}

    assert len(pages("--keep-repeated-lines")) == 22
    assert pages() == {}


def test_fetch_models_refuses_a_model_with_nothing_to_fetch(tmp_path):
    result = runner.invoke(
        app, ["fetch-models", "bedrock:titan", "--to", str(tmp_path)]
    )
    assert result.exit_code == 1
    assert "nothing to fetch" in result.output


def test_fetch_models_names_an_unknown_backend(tmp_path):
    result = runner.invoke(app, ["fetch-models", "nowhere:x", "--to", str(tmp_path)])
    assert result.exit_code == 1
    assert "nowhere" in result.output


def test_mcp_refuses_a_non_loopback_host():
    result = runner.invoke(app, ["mcp", "--http", "--host", "0.0.0.0"])
    assert result.exit_code == 2
    assert "loopback" in result.output


def test_index_workers_flag_is_forwarded(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "intro.md").write_text(DOC)
    seen = {}
    from duckdb_vectors import indexer

    original = indexer.index_folder

    def capturing(*args, **kwargs):
        seen.update(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(indexer, "index_folder", capturing)
    result = runner.invoke(
        app,
        [
            "index",
            str(docs),
            "--db",
            str(tmp_path / "cli.duckdb"),
            "--backend",
            "hashing",
            "--workers",
            "3",
        ],
    )
    assert result.exit_code == 0, result.output
    assert seen["workers"] == 3


def test_index_rejects_zero_workers(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "intro.md").write_text(DOC)
    result = runner.invoke(
        app,
        ["index", str(docs), "--db", str(tmp_path / "cli.duckdb"), "--workers", "0"],
    )
    assert result.exit_code == 2


def test_status_and_doctor_leave_out_a_page_that_is_ignored(tmp_path):
    """A page that is left out on purpose is not reported as missing (#187)."""
    for name in ("archive/old.md", ".obsidian/b.md", "a.md"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(DOC)
    (tmp_path / ".duckdb-vectors.yaml").write_text(
        "embeddings: hashing\nannotation: {model: fake}\n"
        "indexing: {ignore: [archive/]}\n"
    )
    run = ["--manifest", str(tmp_path)]
    status = json.loads(runner.invoke(app, [*run, "status"]).stdout)["pages"]
    assert status["documents"] == 1
    assert status["not_indexed"] == status["stale_annotations"] == ["a.md"]
    findings = runner.invoke(app, [*run, "doctor"]).stdout
    assert "1 page with missing or stale annotations" in findings
