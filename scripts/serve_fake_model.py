"""Serve a model that logs what an agent sends to it, and calls scripted tools.

It speaks the chat completions of OpenAI, and needs the standard library only, so
that it runs in the container of any agent::

    python serve_fake_model.py requests.jsonl calls.json

Each request goes to the log, one JSON value per line. The answers are the tool calls
of the script, in order, as ``{"name": …, "arguments": {…}}``, then "ok".
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

PORT = 8099


def answer(request: dict[str, Any], calls: list[dict[str, Any]]) -> dict[str, Any]:
    """The next scripted call, from the number of results in the conversation."""
    done = sum(message.get("role") == "tool" for message in request["messages"])
    if not request.get("tools") or done >= len(calls):
        return {"role": "assistant", "content": "ok"}
    call = calls[done]
    function = {"name": call["name"], "arguments": json.dumps(call["arguments"])}
    made = {"index": 0, "id": f"call-{done}", "type": "function", "function": function}
    return {"role": "assistant", "content": None, "tool_calls": [made]}


def completion(message: dict[str, Any], stream: bool) -> tuple[str, str]:
    """The body of an answer and its type, in one piece or as events."""
    end = "tool_calls" if "tool_calls" in message else "stop"
    usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
    base = {"id": "fake", "created": 0, "model": "fake", "usage": usage}
    if not stream:
        choice = {"index": 0, "message": message, "finish_reason": end}
        whole = {**base, "object": "chat.completion", "choices": [choice]}
        return json.dumps(whole), "application/json"
    events = [
        {"index": 0, "delta": message, "finish_reason": None},
        {"index": 0, "delta": {}, "finish_reason": end},
    ]
    lines = [
        json.dumps({**base, "object": "chat.completion.chunk", "choices": [event]})
        for event in events
    ]
    return "".join(f"data: {x}\n\n" for x in [*lines, "[DONE]"]), "text/event-stream"


def handler(log: Path, calls: list[dict[str, Any]]) -> type[BaseHTTPRequestHandler]:
    """The HTTP handler that writes to ``log`` and plays ``calls``."""

    class Handler(BaseHTTPRequestHandler):
        def _send(self, body: str, kind: str) -> None:
            data = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            models = [{"id": "fake", "object": "model", "context_length": 200_000}]
            self._send(json.dumps({"object": "list", "data": models}), "text/json")

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            request = json.loads(body)
            with log.open("a", encoding="utf-8") as file:
                file.write(json.dumps(request) + "\n")
            message = answer(request, calls)
            self._send(*completion(message, bool(request.get("stream"))))

    return Handler


def main() -> None:
    log = Path(sys.argv[1])
    calls = json.loads(Path(sys.argv[2]).read_text("utf-8")) if sys.argv[2:] else []
    server = ThreadingHTTPServer(("127.0.0.1", PORT), handler(log, calls))
    server.serve_forever()


if __name__ == "__main__":
    main()
