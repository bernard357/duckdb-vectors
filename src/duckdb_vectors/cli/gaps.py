"""``gaps``: what the knowledge base lacks, and the stage that repairs it."""

import json
from pathlib import Path

import typer

from duckdb_vectors.cli._app import app
from duckdb_vectors.cli._common import (
    DATABASE_OPTION,
    EMBEDDINGS_OPTION,
    OutputFormat,
    emit,
    settings_for,
    usage_errors,
)
from duckdb_vectors.cli.knowledge import ExploreFormat
from duckdb_vectors.cli.status import Collected, outdated_result
from duckdb_vectors.config import Settings
from duckdb_vectors.cycle import some_of
from duckdb_vectors.gaps import (
    Asked,
    Gap,
    Gaps,
    Kind,
    NotChecked,
    annotation_gaps,
    file_gaps,
    label_gaps,
    question_gaps,
    why_late,
)


def _asked(found: Collected) -> dict[str, Asked]:
    """The questions in use, by identifier."""
    from duckdb_vectors.evaluation.quotes import FILE_NAME
    from duckdb_vectors.evaluation.reference import load_reference_set
    from duckdb_vectors.evaluation.validation import load_set

    origin = Path(found.questions["from"]) if found.questions else None
    if origin is None:
        return {}
    if origin.name == FILE_NAME:
        return {
            question.id: Asked(
                text=question.question,
                split=question.split,
                pages=sorted({at.page for at in question.golden_quotes() if at.page}),
            )
            for question in load_reference_set(origin).questions
        }
    return {
        item.id: Asked(
            text=item.text,
            split=item.split,
            pages=sorted({name.rpartition(":")[0] for name in item.golden}),
        )
        for item in load_set(found.work).items
    }


class _Report:
    """The answer of ``gaps``, built one kind after the other."""

    def __init__(self, found: Collected, settings: Settings) -> None:
        self.found = found
        self.settings = settings
        self.answer = Gaps()

    def skip(self, kind: Kind, reason: str, command: str) -> None:
        """Say that ``kind`` was not checked."""
        self.answer.not_checked.append(
            NotChecked(kind=kind, reason=reason, command=f"duckdb-vectors {command}")
        )

    def add(self, gaps: list[Gap]) -> None:
        self.answer.gaps += gaps

    def build(self) -> Gaps:
        """Every kind, in the order of the reference."""
        self._questions()
        self._labels()
        self._files()
        self._annotations()
        return self.answer

    def _latest(self, split: str) -> dict | None:
        """The last result that scored ``split``, unless it is outdated."""
        for path in reversed(self.found.results):
            result = json.loads(path.read_text(encoding="utf-8"))
            if result.get("split") not in (split, "all"):
                continue
            late = outdated_result(path, self.found.questions, self.found.record)
            return None if late else result
        return None

    def _questions(self) -> None:
        kind: Kind = "question without answer"
        asked = self.found.questions
        if asked is None or not asked["questions"]:
            reason = (asked or {}).get("error") or "there is no question"
            broken = asked is not None and asked.get("error")
            self.skip(
                kind, reason, "lint-questions" if broken else "import-questions FILE"
            )
            return
        questions = _asked(self.found)
        if test := self._latest("test"):
            self.answer.test_questions = question_gaps(test, questions)[1]
        result = self._latest("dev")
        if result is None:
            self.skip(
                kind,
                "the development questions have no evaluation on this index",
                "evaluate-retrieval --split dev",
            )
            return
        self.add(question_gaps(result, questions)[0])
        left_out = result.get("excluded") or {}
        names = sorted(
            name
            for name in [*left_out.get("stale", []), *left_out.get("unreachable", [])]
            if name in questions and questions[name].split == "dev"
        )
        if names:
            self.skip(
                kind,
                f"{len(names)} questions quote a text that is not in the pages: "
                f"{some_of(names)}",
                "lint-questions",
            )

    def _labels(self) -> None:
        kinds: tuple[Kind, ...] = (
            "cluster without label",
            "unused label",
            "page without label",
        )
        vocabulary = self.found.vocabulary
        if not self.found.database["exists"]:
            reason, command = "there is no index", "index"
        elif late := why_late(self.found.changes):
            reason, command = late, "index"
        elif vocabulary is None:
            reason, command = "there is no manifest", "init FOLDER"
        elif vocabulary.problems:
            reason, command = vocabulary.problems[0], "assess-topics --check"
        elif not vocabulary.size():
            reason, command = "there is no vocabulary", "assess-topics"
        else:
            from duckdb_vectors.drafts import current_draft
            from duckdb_vectors.store import VectorStore

            with VectorStore(settings=self.settings) as store:
                draft = current_draft(store._con)
                self.add(label_gaps(store._con, vocabulary, draft))
            if draft is None:
                self.skip(kinds[0], "there are no current clusters", "explore")
            return
        for kind in kinds:
            self.skip(kind, reason, command)

    def _files(self) -> None:
        changes = self.found.changes
        if changes is None or not changes.checked:
            reason = changes.reason if changes else why_late(None)
            self.skip("page not indexed", reason, "index")
            return
        self.add(file_gaps(changes))

    def _annotations(self) -> None:
        kind: Kind = "stale annotation"
        annotated = self.found.facts.annotated
        if annotated is None:
            self.skip(kind, "no page is annotated yet", "annotate")
            return
        self.add(annotation_gaps(annotated, self.found.facts.stale_contexts))
        if annotated.reason:
            self.skip(kind, annotated.reason, "annotate")


def _lines(answer: Gaps) -> list[str]:
    """The gaps by kind, then what was not checked."""
    lines: list[str] = []
    for kind in dict.fromkeys(gap.kind for gap in answer.gaps):
        listed = [gap for gap in answer.gaps if gap.kind == kind]
        stages = dict.fromkeys(stage for gap in listed for stage in gap.stages)
        lines += [
            f"{kind} ({len(listed)}), repaired in: {', '.join(stages)}",
            *(f"  {gap.subject}: {gap.evidence}" for gap in listed),
            "",
        ]
    if not answer.gaps:
        lines += ["No gap was found.", ""]
    if tested := answer.test_questions:
        lines += [
            f"Test questions without answer: {tested['without_answer']} of "
            f"{tested['evaluated']}, not named so that the test stays blind.",
            "",
        ]
    if answer.not_checked:
        lines.append("Not checked:")
        lines += [
            f"  {item.kind}: {item.reason}. Run: {item.command}"
            for item in answer.not_checked
        ]
    return lines if lines[-1] else lines[:-1]


@app.command()
def gaps(
    ctx: typer.Context,
    database: str | None = DATABASE_OPTION,
    embeddings: str | None = EMBEDDINGS_OPTION,
    output: ExploreFormat = typer.Option(
        ExploreFormat.text, "--output", help="Output: text (default), json or yaml."
    ),
) -> None:
    """List what the knowledge base lacks, and the stage that repairs it.

    Six kinds: questions without an answer in the first 20 results, clusters
    without a label, labels that no document has, pages without a label, pages
    that are not indexed, and annotations that are stale. A kind that could not
    be checked is named, with the command to run first. The test questions are
    counted, never shown. Nothing is written, and no model is called.
    """
    settings = settings_for(ctx, database, embeddings)
    with usage_errors():
        answer = _Report(Collected(ctx, settings), settings).build()
    if output is ExploreFormat.text:
        typer.echo("\n".join(_lines(answer)))
    else:
        emit(answer.model_dump(), OutputFormat(output.value))
