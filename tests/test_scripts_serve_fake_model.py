"""The model that logs the requests of an agent, and plays scripted calls."""

import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from scripts.serve_fake_model import handler

CALLS = [{"name": "kb__recall", "arguments": {"query": "refund"}}]
TOOLS = [{"type": "function", "function": {"name": "kb__recall"}}]


@pytest.fixture
def ask(tmp_path):
    """Send a request to the model, and read the log with the answer."""
    log = tmp_path / "requests.jsonl"
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler(log, CALLS))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/v1/chat/completions"

    def send(**request) -> str:
        data = json.dumps(request).encode()
        with urllib.request.urlopen(url, data=data, timeout=10) as response:
            return response.read().decode()

    send.log = log
    yield send
    server.shutdown()
    server.server_close()


def test_it_plays_the_calls_then_ends_and_logs_each_request(ask):
    user = {"role": "user", "content": "Go"}
    first = json.loads(ask(messages=[user], tools=TOOLS))["choices"][0]
    function = first["message"]["tool_calls"][0]["function"]
    assert first["finish_reason"] == "tool_calls"
    assert function["name"] == "kb__recall"
    assert json.loads(function["arguments"]) == {"query": "refund"}
    result = {"role": "tool", "content": "{}"}
    last = json.loads(ask(messages=[user, result], tools=TOOLS))["choices"][0]
    assert (last["finish_reason"], last["message"]["content"]) == ("stop", "ok")
    logged = [json.loads(line) for line in ask.log.read_text("utf-8").splitlines()]
    assert [len(request["messages"]) for request in logged] == [1, 2]


def test_a_request_without_tools_gets_no_call(ask):
    """An agent also asks for a title, without tools."""
    answer = json.loads(ask(messages=[{"role": "user", "content": "Title?"}]))
    assert answer["choices"][0]["message"]["content"] == "ok"


def test_it_streams_events(ask):
    body = ask(messages=[{"role": "user", "content": "Go"}], tools=TOOLS, stream=True)
    *events, end = [line for line in body.split("\n\n") if line]
    assert end == "data: [DONE]"
    chunks = [json.loads(event.removeprefix("data: ")) for event in events]
    assert "tool_calls" in chunks[0]["choices"][0]["delta"]
    assert chunks[1]["choices"][0]["finish_reason"] == "tool_calls"
