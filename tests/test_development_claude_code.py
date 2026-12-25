"""The adapter that runs Claude Code for the journeys in ``features/``."""

import json
from pathlib import Path

from development.claude_code import parse, without_path

INPUT = {"message": "How many?"}


def _stream(*events: dict) -> str:
    return "\n".join(json.dumps(event) for event in events) + "\n"


def _start(status: str = "connected") -> dict:
    return {
        "type": "system",
        "subtype": "init",
        "model": "a-model",
        "mcp_servers": [{"name": "kb", "status": status}],
    }


def _call(number: int, tool: str, **arguments) -> dict:
    block = {
        "type": "tool_use",
        "id": f"call-{number}",
        "name": f"mcp__kb__{tool}",
        "input": arguments,
    }
    return {"type": "assistant", "message": {"content": [block]}}


def _answer(number: int, text: str, failed: bool = False) -> dict:
    block = {
        "type": "tool_result",
        "tool_use_id": f"call-{number}",
        "content": [{"type": "text", "text": text}],
        "is_error": failed,
    }
    return {"type": "user", "message": {"content": [block]}}


END = {
    "type": "result",
    "subtype": "success",
    "is_error": False,
    "result": "Two.",
    "total_cost_usd": 0.02,
}


def test_calls_made_together_keep_their_order_and_their_answers():
    execution = parse(
        INPUT,
        _stream(
            _start(),
            _call(1, "count_documents", filters={"a": 1}),
            _call(2, "search", query="x"),
            _answer(2, "wrong filter", failed=True),
            _answer(1, '{"documents": 2}'),
            END,
        ),
        {"changed": []},
    )
    assert execution.succeeded
    assert execution.output == "Two."
    assert execution.tool_names == ["count_documents", "search"]
    count, search = execution.tool_calls
    assert (count.arguments, count.result) == (
        {"filters": {"a": 1}},
        '{"documents": 2}',
    )
    assert (search.result, search.error) == (None, "wrong filter")
    assert execution.final_state == {"changed": []}
    assert execution.metadata == {"model": "a-model", "cost_usd": 0.02}


def test_a_run_without_its_server_or_its_end_has_failed():
    unconnected = parse(INPUT, _stream(_start("failed"), END), {})
    assert not unconnected.succeeded
    assert "server is failed" in str(unconnected.error)
    cut = parse(INPUT, _stream(_start()), {})
    assert "without a result" in str(cut.error)
    refused = {**END, "is_error": True, "subtype": "error_max_budget"}
    assert "error_max_budget" in str(parse(INPUT, _stream(_start(), refused), {}).error)


def test_a_recording_does_not_tell_where_it_was_made():
    folder = Path("/home/someone/tmp/notes")
    text = without_path(f'"{folder}/a.md" in {folder}', folder)
    assert text == '"/notes/a.md" in /notes'
