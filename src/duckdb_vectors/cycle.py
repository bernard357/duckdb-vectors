"""The cycle of managed documentation: six stages, and the next command.

File, index, evaluate, explore, structure, annotate, then index again. The
stages are computed from facts that ``status`` collects, at each call: nothing
here reads a file, a database or a model. After an indexing, search is ready,
and the stages that follow are optional.
"""

import os
import shlex
import subprocess
from typing import Literal

from pydantic import BaseModel

from duckdb_vectors.freshness import Changes

type StageName = Literal[
    "file", "index", "evaluate", "explore", "structure", "annotate"
]
type State = Literal["done", "to do", "to do again", "not checked"]

# The largest number of names that a reason gives.
SHOWN = 3


class Stage(BaseModel):
    """One stage: its state, why, and the command that moves it forward.

    ``paid`` tells that ``command`` can call a paid model; ``alternative`` is
    then what costs nothing, or the command that costs when the first is free.
    """

    stage: StageName
    state: State
    reason: str
    command: str
    paid: bool = False
    alternative: str | None = None
    optional: bool = False


class Questions(BaseModel):
    """The questions that ``evaluate-retrieval`` would score."""

    count: int = 0
    split: bool = True
    pooled: bool = True
    judged: bool = True
    dev: int = 0
    problem: str = ""


class Facts(BaseModel):
    """What ``status`` knows of a knowledge base."""

    manifest: bool = False
    folder: str | None = None
    documents: int | None = None
    indexed: bool = False
    changes: Changes | None = None
    index_model_paid: bool = False
    language_model: bool = False
    language_model_paid: bool = False
    questions: Questions | None = None
    evaluated: bool = False
    evaluation_outdated: str = ""
    clusters: list[tuple[str, str]] = []
    labels: int = 0
    vocabulary_problems: list[str] = []
    annotated: Changes | None = None
    stale_contexts: list[str] = []


def some_of(names: list[str]) -> str:
    """A few names, and how many others there are."""
    shown = ", ".join(names[:SHOWN])
    rest = len(names) - SHOWN
    return f"{shown} and {rest} more" if rest > 0 else shown


def reasons_of(changes: Changes) -> str:
    """What changed, in words."""
    kinds = (
        ("added", changes.added),
        ("modified", changes.modified),
        ("deleted", changes.deleted),
        ("with new labels or contexts", changes.relabelled),
    )
    return "; ".join(
        f"{len(names)} {kind}: {some_of(names)}" for kind, names in kinds if names
    )


def quoted(path: str, windows: bool = os.name == "nt") -> str:
    """``path`` as one word of a command that a person pastes in their shell.

    The command prompt of Windows knows double quotes only.
    """
    return subprocess.list2cmdline([path]) if windows else shlex.quote(path)


def _folder(facts: Facts) -> str:
    return quoted(facts.folder) if facts.folder else "FOLDER"


def _file(facts: Facts) -> Stage:
    command = f"add documents to {_folder(facts)}"
    if facts.documents is None:
        return Stage(
            stage="file",
            state="not checked",
            reason=(facts.changes.reason if facts.changes else "")
            or "the folder of the documents is unknown",
            command=command,
        )
    if not facts.documents:
        return Stage(
            stage="file",
            state="to do",
            reason=f"{facts.folder} has no document that index reads",
            command=command,
        )
    reason = f"{facts.documents} documents"
    if facts.changes and facts.changes.unreadable:
        reason += f"; could not be read: {some_of(facts.changes.unreadable)}"
    return Stage(stage="file", state="done", reason=reason, command=command)


def _index(facts: Facts) -> Stage:
    command = "duckdb-vectors index"
    if not facts.manifest:
        command += f" {_folder(facts)}"

    def stage(state: State, reason: str) -> Stage:
        return Stage(
            stage="index",
            state=state,
            reason=reason,
            command=command,
            paid=facts.index_model_paid,
        )

    changes = facts.changes
    if not facts.indexed:
        return stage("to do", "there is no index yet")
    if changes is None:
        return stage("not checked", "the folder of the documents is unknown")
    if not changes.checked:
        known = facts.documents is not None
        return stage("to do again" if known else "not checked", changes.reason)
    if changes.any:
        return stage("to do again", reasons_of(changes))
    return stage("done", "the index has the last version of every document")


def _evaluate(facts: Facts) -> Stage:
    asked = facts.questions

    def stage(state: State, reason: str, command: str, **more) -> Stage:
        return Stage(
            stage="evaluate",
            state=state,
            reason=reason,
            command=f"duckdb-vectors {command}",
            optional=True,
            **more,
        )

    if not facts.manifest:
        return stage(
            "to do",
            "a manifest keeps the settings of the next stages",
            f"init --pages {_folder(facts)}",
        )
    if asked is not None and asked.problem:
        return stage("to do again", asked.problem, "lint-questions")
    if asked is None or not asked.count:
        more = {}
        if facts.language_model:
            paid = " (calls a paid model)" if facts.language_model_paid else ""
            more["alternative"] = f"duckdb-vectors generate-questions{paid}"
        return stage(
            "to do", "there is no question yet", "import-questions FILE", **more
        )
    if not asked.split:
        return stage("to do", "the questions are not split", "split-questions")
    if not asked.pooled:
        return stage("to do", "no passage to judge yet", "pool-passages")
    if not asked.judged:
        return stage(
            "to do",
            "the passages are not judged",
            "judge-passages",
            paid=facts.language_model_paid,
            alternative="quote the passages that answer in .questions-and-answers.yaml",
        )
    command = "evaluate-retrieval" + (" --split dev" if asked.dev else "")
    costs = {"paid": facts.index_model_paid}
    if not facts.evaluated:
        reason = f"{asked.count} questions wait for an evaluation"
        return stage("to do", reason, command, **costs)
    if facts.evaluation_outdated:
        return stage("to do again", facts.evaluation_outdated, command, **costs)
    return stage(
        "done", f"{asked.count} questions, evaluated on this index", command, **costs
    )


def _explore(facts: Facts) -> Stage:
    current = [name for name, state in facts.clusters if state == "current"]
    state: State = "done" if current else "to do again" if facts.clusters else "to do"
    reason = {
        "done": f"current clusters: {some_of(current)}",
        "to do again": "the text changed after the clusters",
        "to do": "there are no clusters yet",
    }[state]
    return Stage(
        stage="explore",
        state=state,
        reason=reason,
        command="duckdb-vectors explore",
        optional=True,
    )


def _structure(facts: Facts) -> Stage:
    folder = "" if facts.manifest else f" {_folder(facts)}"
    if facts.vocabulary_problems:
        state: State = "to do again"
        reason = facts.vocabulary_problems[0]
    elif facts.labels:
        state, reason = "done", f"{facts.labels} topics and concepts"
    else:
        state, reason = "to do", "there is no vocabulary yet"
    return Stage(
        stage="structure",
        state=state,
        reason=reason,
        command=f"duckdb-vectors assess-topics{folder}",
        alternative=f"duckdb-vectors assess-skos{folder}",
        optional=True,
    )


def _annotate(facts: Facts) -> Stage:
    free = "duckdb-vectors annotate --no-context"

    def stage(state: State, reason: str, **more) -> Stage:
        return Stage(
            stage="annotate",
            state=state,
            reason=reason,
            command="duckdb-vectors annotate",
            optional=True,
            paid=facts.language_model_paid,
            alternative=free if facts.language_model_paid else None,
        ).model_copy(update=more)

    if not facts.manifest:
        return stage(
            "not checked",
            "annotations need a manifest",
            command=f"duckdb-vectors init --pages {_folder(facts)}",
        )
    done = facts.annotated
    if done is None or not done.checked:
        return stage("to do", done.reason if done else "no page is annotated yet")
    late = sorted({*done.added, *done.modified})
    if late:
        return stage("to do again", f"changed since their annotation: {some_of(late)}")
    if facts.stale_contexts:
        return stage(
            "to do again", f"without a current context: {some_of(facts.stale_contexts)}"
        )
    if done.reason:
        return stage("to do again", done.reason)
    return stage("done", "every page is annotated")


def stages_of(facts: Facts) -> list[Stage]:
    """The six stages, in the order of the cycle."""
    return [
        _file(facts),
        _index(facts),
        _evaluate(facts),
        _explore(facts),
        _structure(facts),
        _annotate(facts),
    ]


def next_of(stages: list[Stage]) -> str:
    """The command of the first stage to do, else a search."""
    for stage in stages:
        if stage.state in ("to do", "to do again"):
            return stage.command
    return "duckdb-vectors search QUERY"


def ready_of(stages: list[Stage]) -> str | None:
    """What search can do now, or ``None`` without an index."""
    index = stages[1]
    if index.state == "to do":
        return None
    late = " The index is late." if index.state == "to do again" else ""
    return (
        f"Search is ready: duckdb-vectors search QUERY.{late} "
        "The stages from evaluate to annotate are optional."
    )
