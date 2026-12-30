"""The manifest: loading, validation, variables, discovery and the JSON Schema."""

from pathlib import Path

import jsonschema
import pytest
import yaml

from duckdb_vectors.indexing import DEFAULT_IGNORES, RepositoryWalk
from duckdb_vectors.manifest import (
    MANIFEST_NAME,
    Manifest,
    ManifestError,
    find_manifest,
    json_schema,
    load_manifest,
    parse_model_spec,
)

MANIFESTS = Path(__file__).parent.parent / "fixtures" / "manifests"


def test_minimal_manifest_has_every_default():
    manifest = load_manifest(MANIFESTS / "minimal.yaml", env={})
    assert manifest.version == 1
    assert manifest.recursive is True
    assert manifest.top_k == 20
    assert manifest.embeddings.model == "local:minishlab/potion-multilingual-128M"
    assert manifest.explicit == frozenset({"version"})
    assert manifest.origin("top_k") == "default"


def test_full_manifest_loads_and_resolves_paths(tmp_path):
    manifest = load_manifest(
        MANIFESTS / "full.yaml",
        env={"ANTHROPIC_API_KEY": "k", "BATCH_BUCKET": "b", "BATCH_ROLE_ARN": "r"},
    )
    folder = MANIFESTS.resolve()
    assert manifest.pages == str(folder / "pages")
    assert manifest.database == str(folder / "data" / "vectors.duckdb")
    assert manifest.work == str(folder / ".work")
    assert manifest.top_k == 7
    assert manifest.prefix.fields[0] == "context: $.context"
    assert manifest.suffix.fields == ["notes: $.notes"]
    assert manifest.bm25 is True
    assert manifest.annotation.write_to == "frontmatter"
    assert manifest.origin("prefix.fields") == "manifest"
    assert manifest.skos.scheme == str(folder / "pages" / ".skos.ttl")


def test_a_manifest_without_skos_has_no_scheme(tmp_path):
    (tmp_path / ".duckdb-vectors.yaml").write_text("version: 1\n")
    manifest = load_manifest(tmp_path)
    assert manifest.skos.scheme is None
    assert manifest.origin("skos.scheme") == "default"


@pytest.mark.parametrize(
    ("name", "key", "message"),
    [
        ("unknown-key.yaml", "prefix.field", "Extra inputs"),
        ("bad-version.yaml", "version", "Input should be 1"),
        ("literal-api-key.yaml", "annotation.anthropic_api_key", "${VAR}"),
    ],
)
def test_invalid_manifest_names_key_path_and_file(name, key, message):
    with pytest.raises(ManifestError) as error:
        load_manifest(MANIFESTS / name, env={})
    text = str(error.value)
    assert name in text
    assert key in text
    assert message in text


def test_wrong_type_is_rejected_with_the_key(tmp_path):
    file = tmp_path / MANIFEST_NAME
    file.write_text("top_k: many\n")
    with pytest.raises(ManifestError, match="top_k"):
        load_manifest(file, env={})


def test_bad_tag_spec_and_unknown_provider_are_rejected(tmp_path):
    file = tmp_path / MANIFEST_NAME
    file.write_text("suffix:\n  fields: ['no path']\n")
    with pytest.raises(ManifestError, match="suffix.fields"):
        load_manifest(file, env={})
    file.write_text("annotation:\n  model: mistral:large\n")
    with pytest.raises(ManifestError, match="annotation.model"):
        load_manifest(file, env={})


def test_embeddings_string_shorthand(tmp_path):
    file = tmp_path / MANIFEST_NAME
    file.write_text("embeddings: local:hashing\n")
    manifest = load_manifest(file, env={})
    assert manifest.embeddings.model == "local:hashing"
    assert "embeddings.model" in manifest.explicit


def test_variables_default_and_escape(tmp_path):
    file = tmp_path / MANIFEST_NAME
    file.write_text(
        "pages: ${WHERE}\n"
        "database: ${DB:-fallback.duckdb}\n"
        "work: $${literal}\n"
        "prefix:\n  fields: ['context: $.context']\n",
        encoding="utf-8",
    )
    manifest = load_manifest(file, env={"WHERE": "docs"})
    assert Path(manifest.pages).name == "docs"
    assert Path(manifest.database).name == "fallback.duckdb"
    assert Path(manifest.work).name == "${literal}"
    assert manifest.prefix.fields == ["context: $.context"]


def test_missing_variable_fails_only_when_its_backend_is_active(tmp_path):
    file = tmp_path / MANIFEST_NAME
    file.write_text(
        "annotation:\n"
        "  model: bedrock:eu.model\n"
        "  bedrock_region: eu-west-3\n"
        "  anthropic_api_key: ${ANTHROPIC_API_KEY}\n"
    )
    manifest = load_manifest(file, env={})
    assert manifest.attributes("annotation") == {"region": "eu-west-3"}
    file.write_text(
        "annotation:\n  model: anthropic:m\n  anthropic_api_key: ${ANTHROPIC_API_KEY}\n"
    )
    manifest = load_manifest(file, env={})
    with pytest.raises(ManifestError) as error:
        manifest.attributes("annotation")
    assert "ANTHROPIC_API_KEY" in str(error.value)
    assert "annotation.anthropic_api_key" in str(error.value)


def test_batch_variables_fail_when_required(tmp_path):
    file = tmp_path / MANIFEST_NAME
    file.write_text("batch:\n  bedrock_bucket: ${BATCH_BUCKET}\n")
    manifest = load_manifest(file, env={})
    with pytest.raises(ManifestError, match="BATCH_BUCKET"):
        manifest.require_batch()
    assert load_manifest(file, env={"BATCH_BUCKET": "b"}).require_batch().bedrock_bucket


def test_paths_resolve_against_the_manifest_folder(tmp_path):
    folder = tmp_path / "kb"
    folder.mkdir()
    (folder / MANIFEST_NAME).write_text("pages: pages\n")
    manifest = load_manifest(folder, env={})
    assert manifest.pages == str((folder / "pages").resolve())
    assert manifest.database == str((folder / "vectors.duckdb").resolve())


def test_discovery_order(tmp_path, monkeypatch):
    flagged = tmp_path / "flagged"
    flagged.mkdir()
    (flagged / MANIFEST_NAME).write_text("version: 1\n")
    from_env = tmp_path / "env.yaml"
    from_env.write_text("version: 1\n")
    root = tmp_path / "root"
    sub = root / "a" / "b"
    sub.mkdir(parents=True)
    (root / MANIFEST_NAME).write_text("version: 1\n")
    monkeypatch.chdir(sub)
    assert find_manifest(None, env={}) == (root / MANIFEST_NAME).resolve()
    assert find_manifest(None, env={"DUCKDB_VECTORS_MANIFEST": str(from_env)}) == (
        from_env.resolve()
    )
    assert find_manifest(flagged, env={"DUCKDB_VECTORS_MANIFEST": str(from_env)}) == (
        (flagged / MANIFEST_NAME).resolve()
    )
    assert (
        find_manifest(flagged / MANIFEST_NAME, env={})
        == (flagged / MANIFEST_NAME).resolve()
    )


def test_discovery_finds_nothing_without_a_manifest(tmp_path, monkeypatch):
    lonely = tmp_path / "lonely"
    lonely.mkdir()
    monkeypatch.chdir(lonely)
    assert find_manifest(None, env={}, start=lonely) is None


def test_missing_flagged_manifest_is_an_error(tmp_path):
    with pytest.raises(ManifestError, match="not found"):
        find_manifest(tmp_path / "nope.yaml", env={})


def test_parse_model_spec():
    assert parse_model_spec("bedrock:eu.x:0") == ("bedrock", "eu.x:0")
    assert parse_model_spec("fake") == ("fake", "")
    with pytest.raises(ValueError):
        parse_model_spec(":model")


def test_json_schema_validates_full_manifest():
    raw = yaml.safe_load((MANIFESTS / "full.yaml").read_text())
    jsonschema.validate(raw, json_schema())
    jsonschema.validate({"embeddings": "local:hashing"}, json_schema())
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"unknown": 1}, json_schema())


def test_the_chunking_section_defaults_to_the_plain_composite(tmp_path):
    manifest = load_manifest(MANIFESTS / "minimal.yaml", env={})
    assert manifest.chunking.spec() == "composite"
    assert manifest.chunking.options() == {"max_depth": 3, "overlap_words": 0}


def test_the_projection_defaults_to_nothing():
    manifest = load_manifest(MANIFESTS / "minimal.yaml", env={})
    assert manifest.prefix.fields == []
    assert manifest.suffix.fields == []
    assert manifest.bm25 is False


@pytest.mark.parametrize(
    ("body", "key", "replacement"),
    [
        ("tags:\n  fields: ['c: $.c']\n", "tags", "prefix.fields"),
        ("tags:\n  bm25: true\n", "tags", "bm25"),
        ("chunking:\n  footnotes: keep\n", "chunking.footnotes", "suffix.fields"),
        ("chunking:\n  note_words: 40\n", "chunking.note_words", "suffix.fields"),
    ],
)
def test_a_removed_key_fails_with_its_replacement(tmp_path, body, key, replacement):
    path = tmp_path / MANIFEST_NAME
    path.write_text(f"version: 1\n{body}", encoding="utf-8")
    with pytest.raises(ManifestError, match=key) as error:
        load_manifest(path, env={})
    assert replacement in str(error.value)


@pytest.mark.parametrize(
    ("body", "key"),
    [
        ("colour: blue", "chunking.colour"),
    ],
)
def test_the_chunking_section_rejects_bad_values(tmp_path, body, key):
    path = tmp_path / MANIFEST_NAME
    path.write_text(f"version: 1\nchunking:\n  {body}\n", encoding="utf-8")
    with pytest.raises(ManifestError, match=key):
        load_manifest(path, env={})


def test_the_chunking_section_is_in_the_json_schema():
    assert "chunking" in json_schema()["properties"]


def test_a_home_path_in_the_manifest_is_not_joined_to_its_folder(tmp_path):
    path = tmp_path / MANIFEST_NAME
    path.write_text("version: 1\nwork: ~/questions/book\n", encoding="utf-8")
    manifest = load_manifest(path, env={})
    assert manifest.work == str(Path("~/questions/book").expanduser().resolve())


@pytest.mark.parametrize(
    ("body", "spec"),
    [
        ("max_depth: 3", "composite"),
        ("max_depth: 5", "composite:max_depth=5"),
        ("drop_repeated_lines: true", "composite"),
        ("drop_repeated_lines: false", "composite:drop_repeated_lines=false"),
        ("overlap_words: 0", "composite"),
        ("overlap_words: 40", "composite:overlap_words=40"),
    ],
)
def test_the_chunking_section_sets_the_heading_depth(tmp_path, body, spec):
    path = tmp_path / MANIFEST_NAME
    path.write_text(f"version: 1\nchunking:\n  {body}\n", encoding="utf-8")
    assert load_manifest(path, env={}).chunking.spec() == spec


@pytest.mark.parametrize("depth", [0, 7])
def test_the_heading_depth_is_between_one_and_six(tmp_path, depth):
    path = tmp_path / MANIFEST_NAME
    path.write_text(f"version: 1\nchunking:\n  max_depth: {depth}\n", encoding="utf-8")
    with pytest.raises(ManifestError, match="chunking.max_depth"):
        load_manifest(path, env={})


@pytest.mark.parametrize("overlap", [-1, 300])
def test_the_overlap_is_below_the_target_words(tmp_path, overlap):
    path = tmp_path / MANIFEST_NAME
    path.write_text(
        f"version: 1\nchunking:\n  overlap_words: {overlap}\n", encoding="utf-8"
    )
    with pytest.raises(ManifestError, match="chunking.overlap_words"):
        load_manifest(path, env={})


def test_the_markdown_options_leave_out_the_pdf_key(tmp_path):
    path = tmp_path / MANIFEST_NAME
    path.write_text(
        "version: 1\nchunking:\n  max_depth: 5\n  drop_repeated_lines: false\n",
        encoding="utf-8",
    )
    chunking = load_manifest(path, env={}).chunking
    assert chunking.spec() == "composite:max_depth=5,drop_repeated_lines=false"
    assert chunking.options() == {"max_depth": 5, "overlap_words": 0}


def test_a_wrong_drop_repeated_lines_fails_with_its_path(tmp_path):
    path = tmp_path / MANIFEST_NAME
    path.write_text(
        "version: 1\nchunking:\n  drop_repeated_lines: sometimes\n", encoding="utf-8"
    )
    with pytest.raises(ManifestError, match="chunking.drop_repeated_lines"):
        load_manifest(path, env={})


def test_the_prompts_section_takes_a_text_or_a_file(tmp_path):
    text = "Situate it.\n\n<document>\n{document}\n</document>\n\n{chunk}\n"
    (tmp_path / MANIFEST_NAME).write_text(
        yaml.safe_dump({"prompts": {"generate-section-context": text}})
    )
    manifest = load_manifest(tmp_path, env={})
    assert manifest.prompts.generate_section_context == text
    assert manifest.origin("prompts.generate-section-context") == "manifest"
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "short.md").write_text(text)
    (tmp_path / MANIFEST_NAME).write_text(
        "prompts:\n  generate-section-context: prompts/short.md\n"
    )
    manifest = load_manifest(tmp_path, env={})
    resolved = str((tmp_path / "prompts" / "short.md").resolve())
    assert manifest.prompts.generate_section_context == resolved


@pytest.mark.parametrize("name", ["short", "short-page-language"])
def test_the_candidate_prompts_load_from_a_manifest(tmp_path, name):
    from duckdb_vectors.generation.prompts import custom_prompt

    path = Path(__file__).resolve().parent.parent / "fixtures" / "prompts"
    path = path / f"{name}.md"
    (tmp_path / MANIFEST_NAME).write_text(
        yaml.safe_dump({"prompts": {"generate-section-context": str(path)}})
    )
    value = load_manifest(tmp_path, env={}).prompts.generate_section_context
    prompt = custom_prompt("generate-section-context", value, "contextual-header")
    assert prompt.label.startswith("generate-section-context@")
    assert "20 words" in prompt.user


def test_the_prompts_section_defaults_to_the_packaged_prompts(tmp_path):
    (tmp_path / MANIFEST_NAME).write_text("version: 1\n")
    assert load_manifest(tmp_path, env={}).prompts.generate_section_context is None


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("missing.md", "not found"),
        ("Situate it.\n\n{chunk}\n", "{document}"),
    ],
)
def test_a_bad_prompt_fails_with_its_key_and_the_file(tmp_path, value, message):
    (tmp_path / MANIFEST_NAME).write_text(
        yaml.safe_dump({"prompts": {"generate-section-context": value}})
    )
    with pytest.raises(ManifestError) as error:
        load_manifest(tmp_path, env={})
    assert "prompts.generate-section-context" in str(error.value)
    assert message in str(error.value) and MANIFEST_NAME in str(error.value)


def test_an_unknown_prompt_lists_the_known_prompts(tmp_path):
    (tmp_path / MANIFEST_NAME).write_text("prompts:\n  generate-chunk-context: x\n")
    with pytest.raises(ManifestError, match="generate-section-context"):
        load_manifest(tmp_path, env={})


QUESTION_TEXTS = {
    "generate-local-questions": "Écris {count} questions sur :\n\n{passage}",
    "generate-contextual-questions": "{page}\n{passage}\n{confuser_page}\n{confuser}",
    "generate-footnote-questions": "{page}\n{passage}\n{label}\n{note}",
    "judge-passage-relevance": "{question}\n{answer}\n{page}\n{passage}",
}


@pytest.mark.parametrize("key", sorted(QUESTION_TEXTS))
def test_each_prompt_key_takes_a_text_or_a_file(tmp_path, key):
    attribute = key.replace("-", "_")
    text = QUESTION_TEXTS[key]
    (tmp_path / MANIFEST_NAME).write_text(yaml.safe_dump({"prompts": {key: text}}))
    manifest = load_manifest(tmp_path, env={})
    assert getattr(manifest.prompts, attribute) == text
    assert manifest.origin(f"prompts.{key}") == "manifest"
    (tmp_path / "mine.md").write_text(text, encoding="utf-8")
    (tmp_path / MANIFEST_NAME).write_text(f"prompts:\n  {key}: mine.md\n")
    resolved = str((tmp_path / "mine.md").resolve())
    assert getattr(load_manifest(tmp_path, env={}).prompts, attribute) == resolved


@pytest.mark.parametrize("key", sorted(QUESTION_TEXTS))
def test_a_prompt_text_without_a_placeholder_fails_with_its_key(tmp_path, key):
    text = QUESTION_TEXTS[key].replace("{passage}", "")
    (tmp_path / MANIFEST_NAME).write_text(yaml.safe_dump({"prompts": {key: text}}))
    with pytest.raises(ManifestError, match=f"prompts.{key}.*passage"):
        load_manifest(tmp_path, env={})


def test_an_unknown_prompt_lists_every_key(tmp_path):
    from duckdb_vectors.generation.prompts import PROMPTS

    (tmp_path / MANIFEST_NAME).write_text("prompts:\n  generate-chunk-context: x\n")
    with pytest.raises(ManifestError) as error:
        load_manifest(tmp_path, env={})
    for key in PROMPTS:
        assert key in str(error.value)


def test_the_prompts_section_has_one_field_per_key_of_the_registry():
    from duckdb_vectors.generation.prompts import PROMPTS
    from duckdb_vectors.manifest import PromptsConfig

    fields = PromptsConfig.model_fields.values()
    assert sorted(str(field.alias) for field in fields) == sorted(PROMPTS)
    assert all(field.description for field in fields)


def test_indexing_has_its_documented_defaults():
    from duckdb_vectors.manifest import Manifest

    indexing = Manifest().indexing
    assert indexing.max_file_bytes == 5 * 1024 * 1024
    assert ".m" in indexing.text_extensions
    assert ".json" not in indexing.text_extensions
    assert indexing.ignore == []
    assert "vendor" in indexing.rules().ignore
    assert ".env" in indexing.secrets
    assert indexing.include == []


def test_indexing_overrides_normalize_extensions(tmp_path):
    (tmp_path / MANIFEST_NAME).write_text(
        "indexing:\n"
        "  text_extensions: [JSON, .R]\n"
        "  include: [docs/]\n"
        "  max_file_bytes: 1024\n"
    )
    manifest = load_manifest(tmp_path, env={})
    assert manifest.indexing.text_extensions == [".json", ".r"]
    assert manifest.indexing.include == ["docs/"]
    assert manifest.indexing.max_file_bytes == 1024
    assert manifest.origin("indexing.max_file_bytes") == "manifest"
    rules = manifest.indexing.rules()
    assert rules.text_extensions == frozenset({".json", ".r"})


def test_indexing_accepts_a_zero_size_cap_that_disables_it(tmp_path):
    (tmp_path / MANIFEST_NAME).write_text("indexing:\n  max_file_bytes: 0\n")
    manifest = load_manifest(tmp_path, env={})
    assert manifest.indexing.max_file_bytes == 0
    assert manifest.indexing.rules().max_file_bytes == 0


def test_indexing_rejects_a_negative_size_cap(tmp_path):
    (tmp_path / MANIFEST_NAME).write_text("indexing:\n  max_file_bytes: -1\n")
    with pytest.raises(ManifestError, match="indexing.max_file_bytes"):
        load_manifest(tmp_path, env={})


def test_a_knowledge_base_has_a_title_and_a_description(tmp_path):
    path = tmp_path / MANIFEST_NAME
    path.write_text("version: 1\n")
    bare = load_manifest(path, env={})
    assert (bare.title, bare.description) == (None, None)
    path.write_text("title: ' Engine handbook '\ndescription: |\n  Two\n  lines\n")
    named = load_manifest(path, env={})
    assert (named.title, named.description) == ("Engine handbook", "Two\nlines")


@pytest.mark.parametrize(
    ("line", "message"),
    [
        (f"title: {'t' * 101}", "title"),
        ('title: "two\\nlines"', "one line"),
        (f"description: {'d' * 1001}", "description"),
    ],
)
def test_a_title_or_description_over_its_limit_is_refused(tmp_path, line, message):
    path = tmp_path / MANIFEST_NAME
    path.write_text(line + "\n")
    with pytest.raises(ManifestError, match=message):
        load_manifest(path, env={})


def test_agents_write_no_file_by_default():
    assert Manifest().mcp.write is False
    assert Manifest.model_validate({"mcp": {"write": True}}).mcp.write is True


@pytest.mark.requirement("176-agentic-memory", "FR-008")
def test_a_memory_is_absent_by_default_and_read_only_when_it_is_set():
    assert Manifest().memory is None
    memory = Manifest.model_validate({"memory": {}}).memory
    assert memory is not None
    assert (memory.folder, memory.write) == ("memory", False)


@pytest.mark.requirement("176-agentic-memory", "FR-008", "FR-010")
@pytest.mark.parametrize("folder", ["", ".", "./", "..", "a/../..", "/tmp/x", "C:\\x"])
def test_the_memory_folder_is_under_the_pages(folder):
    with pytest.raises(ValueError, match="folder under the pages"):
        Manifest.model_validate({"memory": {"folder": folder}})


def test_the_memory_folder_has_one_form():
    memory = Manifest.model_validate({"memory": {"folder": "./agents/notes/"}}).memory
    assert memory is not None
    assert memory.folder == "agents/notes"


SHIPPED = ["node_modules/p/README.md", "uv.lock", ".skos.yaml", "vendor/a.go"]


@pytest.mark.requirement("141-repository-as-corpus", "FR-006")
@pytest.mark.parametrize(
    "ignore, kept",
    [
        (["archive/"], []),
        (["!vendor"], ["vendor/a.go"]),
        ([*DEFAULT_IGNORES, "archive/"], []),
    ],
)
def test_ignore_adds_to_the_shipped_list(tmp_path, ignore, kept):
    (tmp_path / MANIFEST_NAME).write_text(
        yaml.safe_dump({"indexing": {"ignore": ignore}})
    )
    walk = RepositoryWalk(tmp_path, load_manifest(tmp_path, env={}).walk_rules())
    assert [n for n in SHIPPED if walk.reason(tmp_path / n) is None] == kept
    archived = walk.reason(tmp_path / "archive" / "old.md")
    assert (archived == "ignored") is ("archive/" in ignore)


def test_the_walk_rules_name_the_memory_folder(tmp_path):
    (tmp_path / MANIFEST_NAME).write_text("memory: {folder: .notes}\n")
    assert load_manifest(tmp_path, env={}).walk_rules().memory == ".notes"
    assert Manifest().walk_rules().memory is None
