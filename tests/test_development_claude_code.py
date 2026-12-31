"""The adapter that runs Claude Code for the journeys in ``features/``."""

import json
import subprocess
from pathlib import Path

import pytest

from development.claude_code import (
    ClaudeCode,
    World,
    parse,
    without_home,
    without_path,
)

INPUT = {"message": "How many?"}


def _stream(*events: dict) -> str:
    return "\n".join(json.dumps(event) for event in events) + "\n"


def _start(status: str = "connected", **more) -> dict:
    return {
        "type": "system",
        "subtype": "init",
        "model": "a-model",
        "mcp_servers": [{"name": "kb", "status": status}],
        **more,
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


@pytest.fixture
def sessions(monkeypatch, tmp_path):
    """Claude Code with the given event streams, one per session.

    It gives the agent, the prompts with their working folders, and the number of
    knowledge bases that were built.
    """
    seen: list[tuple[str, str]] = []
    built: list[Path] = []

    def ready(*streams: str) -> tuple[ClaudeCode, list, list]:
        left = iter(streams)

        def run(arguments, cwd, **options):
            seen.append((arguments[arguments.index("--print") + 1], cwd))
            return subprocess.CompletedProcess(arguments, 0, next(left), "")

        def world() -> World:
            built.append(tmp_path)
            return World(
                command=["server"],
                folder=tmp_path,
                state=lambda: {"sessions": len(seen)},
                prompt=lambda name: f"The text of {name}.",
            )

        monkeypatch.setattr(subprocess, "run", run)
        return ClaudeCode(world, "a-model"), seen, built

    return ready


def test_each_message_is_a_new_session_on_the_same_knowledge_base(sessions):
    agent, seen, built = sessions(
        _stream(_start(), _call(1, "remember"), _answer(1, "kept"), END),
        _stream(
            _start(), _call(1, "recall"), _answer(1, "found"), {**END, "result": "Yes."}
        ),
    )
    execution = agent.run({"messages": ["Remember it.", "Do you know it?"]})
    assert execution.succeeded
    assert [prompt for prompt, _ in seen] == ["Remember it.", "Do you know it?"]
    assert len({folder for _, folder in seen}) == 2
    assert len(built) == 1
    # The ids of the calls start again in each session.
    assert [(call.name, call.result) for call in execution.tool_calls] == [
        ("remember", "kept"),
        ("recall", "found"),
    ]
    assert execution.output == "Yes."
    assert execution.trace == [
        {"message": "Remember it.", "output": "Two.", "calls": ["remember"]},
        {"message": "Do you know it?", "output": "Yes.", "calls": ["recall"]},
    ]
    assert execution.final_state == {"sessions": 2}
    assert execution.metadata == {"model": "a-model", "cost_usd": 0.04}


def test_a_session_that_fails_ends_the_run(sessions):
    agent, seen, _ = sessions(_stream(_start("failed"), END), _stream(_start(), END))
    execution = agent.run({"messages": ["One", "Two"]})
    assert not execution.succeeded
    assert "session 1: the MCP server is failed" in str(execution.error)
    assert len(seen) == 1


def test_one_message_is_saved_as_before(sessions):
    stream = _stream(_start(), _call(1, "search"), _answer(1, "x"), END)
    agent, _, _ = sessions(stream)
    assert agent.run(INPUT) == parse(INPUT, stream, {"sessions": 1})


def test_a_prompt_of_the_server_is_sent_as_the_message(sessions):
    agent, seen, _ = sessions(_stream(_start(), END))
    execution = agent.run({"prompt": "tidy_memory"})
    assert execution.succeeded
    assert execution.input == {"prompt": "tidy_memory"}
    assert [message for message, _ in seen] == ["The text of tidy_memory."]


def test_a_recording_does_not_tell_who_made_it(sessions):
    """Claude Code gives the agent a memory folder in the home of the person."""
    memory = Path.home() / ".claude" / "projects" / "-private-tmp-x1" / "memory"
    text = f"Add it to `{memory.as_posix()}/MEMORY.md`."
    cleaned = "Add it to `~/.claude/projects/session/memory/MEMORY.md`."
    assert without_home(text) == cleaned
    agent, _, _ = sessions(_stream(_start(), {**END, "result": text}))
    assert agent.run(INPUT).output == cleaned


@pytest.fixture
def skilled(monkeypatch, tmp_path):
    """Run Claude Code once with a skill, on a session that starts with ``session``.

    It gives the execution, the arguments, and the files of the plugin.
    """
    skill = tmp_path / "keep-notes"
    skill.mkdir()
    (skill / "SKILL.md").write_text("Keep notes.")

    def ready(session, skills=(skill,), skill_tool=False):
        seen = {}

        def run(arguments, **options):
            seen["arguments"] = arguments
            if "--plugin-dir" in arguments:
                plugin = Path(arguments[arguments.index("--plugin-dir") + 1])
                seen["files"] = {
                    path.relative_to(plugin).as_posix(): path.read_text()
                    for path in plugin.rglob("*")
                    if path.is_file()
                }
            stream = _stream(_start(**session), END)
            return subprocess.CompletedProcess(arguments, 0, stream, "")

        world = World(
            command=["server"],
            folder=tmp_path,
            state=dict,
            skills=list(skills),
            skill_tool=skill_tool,
        )
        monkeypatch.setattr(subprocess, "run", run)
        return ClaudeCode(lambda: world, "a-model").run(INPUT), seen

    return ready


def test_a_skill_is_loaded_as_a_plugin_with_the_tool_that_opens_it(skilled):
    execution, seen = skilled(session={"tools": ["Skill"], "skills": ["kb:keep-notes"]})
    assert execution.succeeded, execution.error
    arguments = seen["arguments"]
    assert arguments[arguments.index("--tools") + 1] == "Skill"
    assert arguments[arguments.index("--allowedTools") + 1] == "mcp__kb,Skill"
    assert seen["files"]["skills/keep-notes/SKILL.md"] == "Keep notes."
    manifest = json.loads(seen["files"][".claude-plugin/plugin.json"])
    assert manifest["name"] == "kb"


@pytest.mark.parametrize(
    ("session", "reason"),
    [
        ({"tools": ["Skill"], "skills": ["dataviz"]}, "the skill keep-notes"),
        ({"tools": ["Skill"]}, "the skill keep-notes"),
        ({"tools": [], "skills": ["kb:keep-notes"]}, "the tool Skill"),
    ],
)
def test_a_run_that_did_not_get_its_skill_has_failed(skilled, session, reason):
    execution, _ = skilled(session=session)
    assert not execution.succeeded
    assert f"the session is without {reason}" in str(execution.error)


def test_the_tool_alone_compares_a_run_without_the_skill(skilled):
    execution, seen = skilled(skills=(), skill_tool=True, session={"tools": ["Skill"]})
    assert execution.succeeded, execution.error
    assert "--plugin-dir" not in seen["arguments"]
    assert "Skill" in seen["arguments"]


def test_without_a_skill_the_arguments_are_those_of_before(skilled):
    execution, seen = skilled(skills=(), session={})
    assert execution.succeeded, execution.error
    arguments = seen["arguments"]
    assert arguments[arguments.index("--tools") + 1] == ""
    assert arguments[arguments.index("--allowedTools") + 1] == "mcp__kb"
    assert "--plugin-dir" not in arguments


def test_the_use_of_a_skill_is_a_call(skilled):
    call = _call(1, "Skill", skill="kb:keep-notes")
    call["message"]["content"][0]["name"] = "Skill"
    execution = parse(INPUT, _stream(_start(), call, _answer(1, "Launching"), END), {})
    [used] = execution.tool_calls
    assert (used.name, used.arguments) == ("Skill", {"skill": "kb:keep-notes"})


def test_an_agent_can_read_files_without_a_server(tmp_path, monkeypatch):
    asked = {}

    def run(arguments, **options):
        asked.update(arguments=arguments, cwd=options["cwd"])
        start = {"type": "system", "subtype": "init", "model": "m", "mcp_servers": []}
        return subprocess.CompletedProcess(arguments, 0, _stream(start, END), "")

    monkeypatch.setattr(subprocess, "run", run)
    world = World(command=["unused"], folder=tmp_path, files=tmp_path, state=dict)
    done = ClaudeCode(lambda: world, "sonnet").run(dict(INPUT))
    assert done.succeeded
    assert asked["cwd"] == tmp_path
    given = asked["arguments"]
    for option in ("--tools", "--allowedTools"):
        assert given[given.index(option) + 1] == "Grep,Glob,Read"
    servers = given[given.index("--mcp-config") + 1]
    assert json.loads(servers) == {"mcpServers": {}}


def test_the_words_added_to_a_prompt_follow_its_text(tmp_path, monkeypatch):
    asked = []

    def run(arguments, **options):
        asked.append(arguments[arguments.index("--print") + 1])
        return subprocess.CompletedProcess(arguments, 0, _stream(_start(), END), "")

    monkeypatch.setattr(subprocess, "run", run)
    world = World(
        command=["server"], folder=tmp_path, state=dict, prompt=lambda name: f"<{name}>"
    )
    agent = ClaudeCode(lambda: world, "sonnet")
    agent.run({"prompt": "tidy"})
    agent.run({"prompt": "tidy", "added": "Go on."})
    assert asked == ["<tidy>", "<tidy>\n\nGo on."]
