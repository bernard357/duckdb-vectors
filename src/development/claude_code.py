"""Run Claude Code on a prompt, with one MCP server and nothing else.

``pytest-agent-bdd`` needs an adapter for the agent under test. This one runs
``claude --print`` once per message and turns its event stream into an
``AgentExecution``. The run is isolated: no built-in tool, no setting, plugin
or memory of the person who records, and an empty working folder. The agent
only has the tools of the knowledge base, so a run tells how well the server
guides an agent, not what an agent finds by reading the files itself.

Claude Code still tells the agent about a memory of its own, in files. That
folder is new and empty for each session, and the agent cannot write in it. It
competes with the memory of the server, as it does for a real user.
"""

import json
import re
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from pytest_agent_bdd import AgentExecution, ToolCall
from pytest_agent_bdd.models import COMPLETED, FAILED

SERVER = "kb"
_PREFIX = f"mcp__{SERVER}__"


class ClaudeCodeError(Exception):
    """A run that did not complete: the reason is the message."""


class World(BaseModel):
    """What one run works on, built for it alone."""

    command: list[str]
    """The command that starts the MCP server."""
    folder: Path
    """The knowledge base; its path never reaches a recording."""
    state: Callable[[], dict[str, Any]]
    """What the run left behind, as JSON values."""
    prompt: Callable[[str], str] | None = None
    """The text of a prompt of the server, as a client gets it from its name."""


class ClaudeCode:
    """An agent adapter: ``world`` builds a fresh knowledge base for each run."""

    def __init__(
        self,
        world: Callable[[], World],
        model: str,
        budget_usd: float = 0.5,
        timeout: float = 240,
    ) -> None:
        self._world = world
        self._model = model
        self._budget = budget_usd
        self._timeout = timeout

    def run(self, input: Any) -> AgentExecution:
        """Run the agent on the ``message`` of ``input``, or on its ``messages``.

        A ``prompt`` names a prompt of the server, and its text is the message.
        Each message is a new session of the agent, on the same knowledge base: what
        it learned in one is known in the next only if it wrote it down.
        """
        world = self._world()
        if "messages" not in input:
            message = input.get("message")
            if message is None:
                assert world.prompt is not None
                message = world.prompt(input["prompt"])
            stream, problem = self._session(message, world)
            return parse(input, stream, world.state(), problem)
        sessions = []
        for message in input["messages"]:
            stream, problem = self._session(message, world)
            sessions.append(parse({"message": message}, stream, {}, problem))
            if not sessions[-1].succeeded:
                break
        return joined(input, sessions, world.state())

    def _session(self, prompt: str, world: World) -> tuple[str, str | None]:
        """The event stream of one session, and why it failed."""
        problem = None
        with tempfile.TemporaryDirectory() as empty:
            try:
                done = subprocess.run(
                    self._arguments(prompt, world.command),
                    cwd=empty,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    encoding="utf-8",
                    timeout=self._timeout,
                    check=False,
                )
                stream = done.stdout
                if done.returncode:
                    problem = f"claude exited with status {done.returncode}"
            except subprocess.TimeoutExpired:
                stream, problem = "", f"no answer after {self._timeout:g} seconds"
        return without_home(without_path(stream, world.folder)), problem

    def _arguments(self, prompt: str, server: list[str]) -> list[str]:
        command, *arguments = server
        servers = {"mcpServers": {SERVER: {"command": command, "args": arguments}}}
        return [
            "claude",
            "--print",
            prompt,
            "--model",
            self._model,
            "--tools",
            "",
            "--allowedTools",
            f"mcp__{SERVER}",
            "--strict-mcp-config",
            "--mcp-config",
            json.dumps(servers),
            "--setting-sources",
            "",
            "--no-session-persistence",
            "--output-format",
            "stream-json",
            "--verbose",
            "--max-budget-usd",
            str(self._budget),
        ]


def without_path(text: str, folder: Path) -> str:
    """``text`` without the place of ``folder`` on the machine that records."""
    for path in (folder.resolve(), folder):
        text = text.replace(str(path), f"/{folder.name}")
    return text


def without_home(text: str) -> str:
    """``text`` without the home folder of the person who records."""
    text = text.replace(Path.home().as_posix(), "~")
    return re.sub(r"(\.claude/projects/)[^/\s\"]+", r"\1session", text)


def parse(
    input: Any, stream: str, state: dict[str, Any], problem: str | None = None
) -> AgentExecution:
    """The execution that a ``stream-json`` output of Claude Code describes."""
    calls: dict[str, ToolCall] = {}
    metadata: dict[str, Any] = {}
    output = None
    finished = False
    for line in stream.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if event["type"] == "system" and event.get("subtype") == "init":
            metadata["model"] = event.get("model")
            servers = {item["name"]: item["status"] for item in event["mcp_servers"]}
            if servers.get(SERVER) != "connected":
                problem = problem or f"the MCP server is {servers.get(SERVER)}"
        elif event["type"] in ("assistant", "user"):
            for block in _blocks(event):
                if block["type"] == "tool_use":
                    name = block["name"].removeprefix(_PREFIX)
                    calls[block["id"]] = ToolCall(name, block["input"])
                elif block["type"] == "tool_result":
                    call = calls[block["tool_use_id"]]
                    text = _text(block.get("content"))
                    failed = bool(block.get("is_error"))
                    calls[block["tool_use_id"]] = ToolCall(
                        call.name,
                        call.arguments,
                        None if failed else text,
                        text if failed else None,
                    )
        elif event["type"] == "result":
            finished = True
            output = event.get("result")
            metadata["cost_usd"] = event.get("total_cost_usd")
            if event.get("is_error"):
                problem = problem or f"{event.get('subtype')}: {output}"
    if not finished:
        problem = problem or "the event stream ended without a result"
    return AgentExecution(
        input=input,
        output=output,
        tool_calls=list(calls.values()),
        final_state=state,
        status=FAILED if problem else COMPLETED,
        error=ClaudeCodeError(problem) if problem else None,
        metadata=metadata,
    )


def joined(
    input: Any, sessions: list[AgentExecution], state: dict[str, Any]
) -> AgentExecution:
    """One execution for several sessions.

    It has the calls of all of them and the answer of the last one. The trace tells
    the sessions apart.
    """
    last = sessions[-1]
    costs = [session.metadata.get("cost_usd") or 0 for session in sessions]
    problem = None if last.succeeded else f"session {len(sessions)}: {last.error}"
    return AgentExecution(
        input=input,
        output=last.output,
        tool_calls=[call for session in sessions for call in session.tool_calls],
        trace=[
            {
                "message": session.input["message"],
                "output": session.output,
                "calls": session.tool_names,
            }
            for session in sessions
        ],
        final_state=state,
        status=last.status,
        error=ClaudeCodeError(problem) if problem else None,
        metadata={**last.metadata, "cost_usd": round(sum(costs), 6)},
    )


def _blocks(event: dict[str, Any]) -> list[dict[str, Any]]:
    content = event["message"]["content"]
    return content if isinstance(content, list) else []


def _text(content: Any) -> str:
    if isinstance(content, list):
        return "".join(block.get("text", "") for block in content)
    return content or ""
