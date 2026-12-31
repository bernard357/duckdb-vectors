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

A world may give skills to the agent. It then sees their names and descriptions, and
opens one with the tool ``Skill``. A run whose agent did not get them has failed: it
would look like a test of the skill, and test nothing.
"""

import json
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from pytest_agent_bdd import AgentExecution, ToolCall
from pytest_agent_bdd.models import COMPLETED, FAILED

SERVER = "kb"
SKILL_TOOL = "Skill"
FILE_TOOLS = "Grep,Glob,Read"
_PREFIX = f"mcp__{SERVER}__"


class ClaudeCodeError(Exception):
    """A run that did not complete: the reason is the message."""


class World(BaseModel):
    """What one run works on, built for it alone."""

    command: list[str]
    """The command that starts the MCP server. Not used with ``files``."""
    folder: Path
    """The knowledge base; its path never reaches a recording."""
    state: Callable[[], dict[str, Any]]
    """What the run left behind, as JSON values."""
    prompt: Callable[[str], str] | None = None
    """The text of a prompt of the server, as a client gets it from its name."""
    skills: list[Path] = []
    """The folders of the skills that the agent may open."""
    files: Path | None = None
    """Give the tools that read the files of this folder, and no MCP server."""
    skill_tool: bool = False
    """Give the tool ``Skill`` without a skill, to compare a run with one."""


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

        A ``prompt`` names a prompt of the server, and its text is the message. What
        the person writes after its name, in ``added``, follows it.
        Each message is a new session of the agent, on the same knowledge base: what
        it learned in one is known in the next only if it wrote it down.
        """
        world = self._world()
        if "messages" not in input:
            message = input.get("message")
            if message is None:
                assert world.prompt is not None
                message = world.prompt(input["prompt"])
                if added := input.get("added"):
                    message = f"{message}\n\n{added}"
            stream, problem = self._session(message, world)
            served = world.files is None
            return parse(input, stream, world.state(), problem, world.skills, served)
        sessions = []
        for message in input["messages"]:
            stream, problem = self._session(message, world)
            sessions.append(
                parse({"message": message}, stream, {}, problem, world.skills)
            )
            if not sessions[-1].succeeded:
                break
        return joined(input, sessions, world.state())

    def _session(self, prompt: str, world: World) -> tuple[str, str | None]:
        """The event stream of one session, and why it failed."""
        problem = None
        with (
            tempfile.TemporaryDirectory() as empty,
            tempfile.TemporaryDirectory() as plugin,
        ):
            arguments = self._arguments(prompt, world.command)
            if world.files is not None:
                arguments[arguments.index("--tools") + 1] = FILE_TOOLS
                arguments[arguments.index("--allowedTools") + 1] = FILE_TOOLS
                arguments[arguments.index("--mcp-config") + 1] = '{"mcpServers": {}}'
            if world.skills or world.skill_tool:
                arguments[arguments.index("--tools") + 1] = SKILL_TOOL
                arguments[arguments.index("--allowedTools") + 1] += f",{SKILL_TOOL}"
            if world.skills:
                make_plugin(Path(plugin), world.skills)
                arguments += ["--plugin-dir", plugin]
            try:
                done = subprocess.run(
                    arguments,
                    cwd=world.files or empty,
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


def make_plugin(folder: Path, skills: Sequence[Path]) -> None:
    """Put a copy of the skills in a plugin, which one session can load."""
    manifest = folder / ".claude-plugin" / "plugin.json"
    manifest.parent.mkdir()
    about = {"name": SERVER, "version": "0.0.0", "description": "Skills under test"}
    manifest.write_text(json.dumps(about), encoding="utf-8")
    for skill in skills:
        shutil.copytree(skill, folder / "skills" / skill.name)


def missing_skill(event: dict[str, Any], skills: Sequence[Path]) -> str | None:
    """What the start of a session lacks to use ``skills``."""
    if not skills:
        return None
    for skill in skills:
        if f"{SERVER}:{skill.name}" not in event.get("skills", []):
            return f"the session is without the skill {skill.name}"
    if SKILL_TOOL not in event.get("tools", []):
        return f"the session is without the tool {SKILL_TOOL}"
    return None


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
    input: Any,
    stream: str,
    state: dict[str, Any],
    problem: str | None = None,
    skills: Sequence[Path] = (),
    served: bool = True,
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
            if served and servers.get(SERVER) != "connected":
                problem = problem or f"the MCP server is {servers.get(SERVER)}"
            problem = problem or missing_skill(event, skills)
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
