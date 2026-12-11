"""Generation: prompts as package data, engines, usage and the missing SDKs."""

import sys
from types import SimpleNamespace

import pytest

from duckdb_vectors.batch.queue import BatchQueue, Deferred
from duckdb_vectors.generation import (
    MissingSdkError,
    Model,
    Usage,
    load_prompt,
    make_engine,
)
from duckdb_vectors.generation.anthropic import AnthropicEngine, to_messages_content
from duckdb_vectors.generation.bedrock import BedrockEngine
from duckdb_vectors.generation.openai import OpenAIEngine
from duckdb_vectors.generation.prompts import prompt_names
from duckdb_vectors.manifest import parse_model_spec

ALL_PROMPTS = [
    ("contextual-header", 1),
    ("query-local", 1),
    ("query-local", 2),
    ("query-contextual", 1),
    ("query-contextual", 2),
    ("query-footnote", 1),
    ("query-generation", 1),
    ("relevance-judge", 1),
]
BLOCKS = [
    {"text": "the page"},
    {"cachePoint": {"type": "default"}},
    {"text": "the section"},
]


@pytest.mark.parametrize(("name", "version"), ALL_PROMPTS)
def test_prompts_load_through_importlib_resources_and_declare_their_inputs(
    name, version
):
    prompt = load_prompt(name, version)
    assert f"{name}.v{version}.md" in prompt_names()
    assert prompt.name == name
    assert prompt.placeholders() == set(prompt.inputs)
    assert prompt.system


def test_no_prompt_of_the_removed_classification_ships():
    assert not [n for n in prompt_names() if n.startswith(("tagging", "schema"))]
    assert len(prompt_names()) == len(ALL_PROMPTS)


def test_leakage_guard_of_the_prompts():
    for name in ("query-local", "query-contextual", "relevance-judge"):
        prompt = load_prompt(name)
        assert prompt.sees_tags is False
        assert not {"tags", "schema", "metadata", "context"} & set(prompt.inputs)
    assert load_prompt("contextual-header", 1).sees_queries is False


def test_render_requires_every_input():
    prompt = load_prompt("query-local")
    assert "Refunds" in prompt.render(passage="Refunds take 30 days.", count="2")
    with pytest.raises(ValueError, match="missing inputs"):
        prompt.render(passage="x")


def test_model_specs_parse_for_each_provider():
    assert parse_model_spec("bedrock:eu.anthropic.m:0") == (
        "bedrock",
        "eu.anthropic.m:0",
    )
    assert parse_model_spec("anthropic:claude-haiku-4-5") == (
        "anthropic",
        "claude-haiku-4-5",
    )
    assert parse_model_spec("openai:gpt-4o-mini") == ("openai", "gpt-4o-mini")
    assert parse_model_spec("fake") == ("fake", "")


def test_make_engine_selects_the_engine_by_prefix():
    assert type(make_engine("fake")).__name__ == "FakeEngine"
    assert isinstance(make_engine("bedrock:m", {"region": "eu-west-3"}), BedrockEngine)
    assert isinstance(make_engine("anthropic:m", {"api_key": "k"}), AnthropicEngine)
    assert isinstance(make_engine("openai:m", {"base_url": "http://x"}), OpenAIEngine)
    with pytest.raises(ValueError, match="Unknown generation provider"):
        make_engine("mistral:large")


def test_bedrock_engine_maps_blocks_and_usage():
    calls = []

    class Client:
        def converse(self, **kwargs):
            calls.append(kwargs)
            return {
                "output": {"message": {"content": [{"text": " answer "}]}},
                "usage": {
                    "inputTokens": 3,
                    "outputTokens": 2,
                    "cacheReadInputTokens": 7,
                    "cacheWriteInputTokens": 5,
                },
            }

    usage = Usage()
    engine = BedrockEngine("m", {"region": "eu-west-3"}, client=Client())
    engine.usage = usage
    assert engine.invoke("sys", BLOCKS, 50) == "answer"
    assert calls[0]["modelId"] == "m" and calls[0]["system"] == [{"text": "sys"}]
    assert calls[0]["messages"][0]["content"] == BLOCKS  # cache point kept
    assert calls[0]["inferenceConfig"] == {"maxTokens": 50, "temperature": 0}
    assert engine.region == "eu-west-3"
    assert (usage.input_tokens, usage.output_tokens) == (3, 2)
    assert (usage.cache_read_tokens, usage.cache_write_tokens) == (7, 5)


def test_anthropic_engine_marks_the_prefix_for_caching():
    assert to_messages_content(BLOCKS) == [
        {"type": "text", "text": "the page", "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": "the section"},
    ]
    seen = {}

    class Messages:
        def create(self, **kwargs):
            seen.update(kwargs)
            usage = SimpleNamespace(
                input_tokens=4,
                output_tokens=1,
                cache_creation_input_tokens=6,
                cache_read_input_tokens=9,
            )
            return SimpleNamespace(content=[SimpleNamespace(text=" hi ")], usage=usage)

    engine = AnthropicEngine(
        "claude", {"api_key": "k"}, client=SimpleNamespace(messages=Messages())
    )
    engine.usage = Usage()
    assert engine.invoke("sys", BLOCKS, 20) == "hi"
    assert seen["model"] == "claude" and seen["max_tokens"] == 20
    assert seen["system"] == [{"type": "text", "text": "sys"}]
    assert seen["messages"][0]["content"][0]["cache_control"]
    assert (engine.usage.cache_write_tokens, engine.usage.cache_read_tokens) == (6, 9)
    assert engine.usage.input_tokens == 4


def test_openai_engine_joins_blocks_and_counts_cached_tokens():
    seen = {}

    class Completions:
        def create(self, **kwargs):
            seen.update(kwargs)
            usage = SimpleNamespace(
                prompt_tokens=10,
                completion_tokens=3,
                prompt_tokens_details=SimpleNamespace(cached_tokens=4),
            )
            message = SimpleNamespace(content=" ok ")
            return SimpleNamespace(
                choices=[SimpleNamespace(message=message)], usage=usage
            )

    client = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    engine = OpenAIEngine(
        "gpt", {"base_url": "http://localhost:11434/v1"}, client=client
    )
    engine.usage = Usage()
    assert engine.invoke("sys", BLOCKS, 30) == "ok"
    assert seen["messages"] == [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "the pagethe section"},
    ]
    assert (engine.usage.input_tokens, engine.usage.cache_read_tokens) == (6, 4)
    assert engine.usage.output_tokens == 3


@pytest.mark.parametrize(
    ("spec", "module", "extra"),
    [("anthropic:m", "anthropic", "anthropic"), ("openai:m", "openai", "openai")],
)
def test_a_missing_sdk_names_its_extra(monkeypatch, spec, module, extra):
    monkeypatch.setitem(sys.modules, module, None)
    engine = make_engine(spec)
    with pytest.raises(MissingSdkError, match=rf"duckdb-vectors\[{extra}\]"):
        engine.invoke("s", [{"text": "t"}], 5)


def test_a_missing_boto3_names_the_bedrock_extra(monkeypatch):
    monkeypatch.setitem(sys.modules, "boto3", None)
    with pytest.raises(MissingSdkError, match=r"duckdb-vectors\[bedrock\]"):
        make_engine("bedrock:m").invoke("s", [{"text": "t"}], 5)


def test_a_cost_is_reported_only_for_models_with_a_known_price():
    usage = Usage(input_tokens=1_000_000, output_tokens=1_000_000)
    assert usage.report("eu.anthropic.claude-haiku-4-5-20251001-v1:0")[
        "usd_estimate"
    ] == pytest.approx(6.0)
    assert "usd_estimate" not in usage.report("gpt-4o-mini")


def test_model_counts_calls_and_defers_to_the_batch_queue(tmp_path):
    model = Model("fake")
    model.text("sys", "situate this chunk <chunk>x y z</chunk>")
    assert model.usage.calls == 1
    queued = Model("fake", batch=BatchQueue(tmp_path / "batch"))
    with pytest.raises(Deferred):
        queued.text("sys", "user")
    assert queued.batch.deferred == 1


@pytest.mark.parametrize(
    ("name", "version"),
    [("query-local", 2), ("query-contextual", 2), ("query-footnote", 1)],
)
def test_question_prompts_ask_for_the_language_of_the_passage(name, version):
    prompt = load_prompt(name, version)
    assert "in the language of the passage" in prompt.user
    assert prompt.sees_tags is False


def test_the_footnote_prompt_gets_a_question_from_the_fake_model():
    import json

    from duckdb_vectors.generation.fake import fake_invoke

    prompt = load_prompt("query-footnote")
    text = prompt.render(
        page="Opening",
        passage="Revenue grew[^rev] in Europe.",
        label="rev",
        note="Lyon",
    )
    answer = json.loads(fake_invoke(prompt.system, [{"text": text}], 600))
    assert answer["question"] and "Lyon" in answer["question"]


SHORT = (
    "Please situate this chunk in five words.\n\n"
    "<document>\n{document}\n</document>\n\n"
    "<chunk>\n{chunk}\n</chunk>"
)


def test_a_custom_prompt_text_keeps_the_packaged_system_and_hashes_its_text():
    from duckdb_vectors.generation.prompts import custom_prompt

    prompt = custom_prompt("generate-section-context", SHORT, "contextual-header")
    assert prompt.system == load_prompt("contextual-header").system
    assert prompt.user == SHORT
    assert prompt.inputs == ["document", "chunk"]
    assert prompt.digest and prompt.label == f"generate-section-context@{prompt.digest}"
    assert prompt.cache_parts() == ("generate-section-context", prompt.digest)


def test_the_default_prompt_text_is_the_packaged_prompt():
    from duckdb_vectors.generation.prompts import custom_prompt

    default = load_prompt("contextual-header")
    for value in (None, default.user, default.user + "\n"):
        prompt = custom_prompt("generate-section-context", value, "contextual-header")
        assert prompt == default
        assert prompt.label == "contextual-header.v1"
        assert prompt.cache_parts() == ("contextual-header", 1)


def test_a_custom_prompt_file_may_use_the_packaged_format(tmp_path):
    from duckdb_vectors.generation.prompts import custom_prompt

    plain = tmp_path / "short.md"
    plain.write_text(SHORT, encoding="utf-8")
    assert custom_prompt("x", str(plain), "contextual-header").user == SHORT
    framed = tmp_path / "framed.md"
    framed.write_text(
        "---\nprompt: mine\nversion: 3\ninputs: [document, chunk]\n"
        "sees_queries: false\n---\n## System\n\nBe brief.\n\n## User\n\n" + SHORT,
        encoding="utf-8",
    )
    prompt = custom_prompt("x", str(framed), "contextual-header")
    assert prompt.system == "Be brief." and prompt.user == SHORT


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("<chunk>{chunk}</chunk>", "{document}"),
        ("{chunk} then {document}", "before"),
        ("{document} {chunk} {other}", "{other}"),
        ("no-such-prompt.md", "not found"),
    ],
)
def test_a_custom_prompt_without_its_placeholders_is_refused(value, message):
    from duckdb_vectors.generation.prompts import custom_prompt

    with pytest.raises(ValueError, match=message):
        custom_prompt("x", value, "contextual-header")


REGISTRY = {
    "generate-section-context": ("contextual-header", 1),
    "generate-local-questions": ("query-local", 2),
    "generate-contextual-questions": ("query-contextual", 2),
    "generate-footnote-questions": ("query-footnote", 1),
    "judge-passage-relevance": ("relevance-judge", 1),
}


def test_the_reference_prompts_are_read_from_fixtures_in_a_checkout():
    from pathlib import Path

    from duckdb_vectors.generation.prompts import prompts_folder

    checkout = Path(__file__).resolve().parents[1] / "fixtures" / "prompts"
    assert prompts_folder() == checkout
    for name in prompt_names():
        assert (checkout / name).is_file()


def test_the_candidate_prompts_are_no_packaged_prompts():
    assert "short.md" not in prompt_names()
    assert all(name.count(".v") == 1 for name in prompt_names())


def test_the_registry_names_the_packaged_prompt_of_each_key():
    from duckdb_vectors.generation.prompts import PROMPTS, prompt_for

    assert {key: (p.name, p.version) for key, p in PROMPTS.items()} == REGISTRY
    for key, (name, version) in REGISTRY.items():
        assert prompt_for(key, None) == load_prompt(name, version)
        assert PROMPTS[key].file().name == f"{name}.v{version}.md"
        assert PROMPTS[key].file().is_file()


@pytest.mark.parametrize("key", sorted(REGISTRY))
def test_a_prompt_text_without_its_placeholders_is_refused_for_each_key(key):
    from duckdb_vectors.generation.prompts import prompt_for

    with pytest.raises(ValueError, match="no \\{"):
        prompt_for(key, "Answer in French: {nothing}")


def test_a_question_prompt_may_order_its_placeholders_freely():
    from duckdb_vectors.generation.prompts import prompt_for

    text = "Écris {count} questions en français sur ce passage :\n\n{passage}"
    prompt = prompt_for("generate-local-questions", text)
    assert prompt.label.startswith("generate-local-questions@")
    assert prompt.system == load_prompt("query-local", 2).system
    reversed_text = "Passage : {passage}\n\nÉcris {count} questions."
    assert prompt_for("generate-local-questions", reversed_text).user == reversed_text
