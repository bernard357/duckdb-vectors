"""Questions and answers of a knowledge base, in one multi-document YAML file.

``.questions-and-answers.yaml`` at the root of the pages is a stream of YAML
documents, one per question, separated by ``---``. There is no envelope: the
knowledge base names the corpus, its licence covers the file, and git carries
the provenance. Each document holds the question, an optional answer, the
split, and the evidence quotes graded against it::

    id: q-7f3c9a1b2e4d
    question: How long does a refund take?
    hash: 9f2a3c1b7d4e
    answer: Thirty days from the purchase.
    split: test
    evidence:
    - page: refund-policy.md
      quote: A refund takes thirty days from the purchase.
      grades: {agent: 2, human: 2}
    ---
    id: q-91b0de4421a7
    ...

A question is set aside by commenting its document out: the loader skips it and
the writer keeps it. The ``hash`` covers the normalized question and the sorted
normalized quotes, so a cosmetic edit keeps the evidence while a substantive
one makes ``review-questions`` recreate it. The digest identifies the question
set across runs, whatever the order, the comments or the grading channel.
"""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from duckdb_vectors.evaluation.quotes import normalize

GOLDEN_GRADE = 1
GRADES = (0, 1, 2)
SPLITS = ("dev", "test")
EFFECTIVE = "effective"
_SPLIT = re.compile(r"(?m)^---[ \t]*$\n?")
_HASH = re.compile(r"^[0-9a-f]{12}$")


class ReferenceError(ValueError):
    """The questions file cannot be used; the message names the document."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(_Strict):
    """One quoted passage graded against a question, by channel."""

    page: str = ""
    quote: str
    grades: dict[str, int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _valid(self) -> "Evidence":
        if not self.quote.strip():
            where = self.page or "the knowledge base"
            raise ValueError(f"evidence on {where} has an empty quote")
        for channel, grade in self.grades.items():
            if not channel.strip():
                raise ValueError("a grade needs a channel name")
            if grade not in GRADES:
                raise ValueError(f"grade {grade} of {channel} is not 0, 1 or 2")
        return self

    def grade(self, channel: str = EFFECTIVE) -> int:
        """The grade of ``channel``; the effective one by default.

        The effective grade is the human one when present, else the agent one,
        else the highest known channel. A channel that is asked for but absent
        falls back to the effective grade.
        """
        if channel != EFFECTIVE and channel in self.grades:
            return self.grades[channel]
        if "human" in self.grades:
            return self.grades["human"]
        if "agent" in self.grades:
            return self.grades["agent"]
        return max(self.grades.values(), default=0)

    def canonical(self) -> tuple:
        return (self.page, normalize(self.quote), self.grade())


class ReferenceQuestion(_Strict):
    """One question of the file, with its evidence."""

    id: str = ""
    question: str
    hash: str = ""
    answer: str = ""
    split: str = ""
    evidence: list[Evidence] = Field(default_factory=list)

    @property
    def quotes(self) -> list[str]:
        return [evidence.quote for evidence in self.evidence]

    def golden_quotes(self, channel: str = EFFECTIVE) -> list[Evidence]:
        """The quoted passages graded 1 or more, in the order of the evidence."""
        return [
            evidence
            for evidence in self.evidence
            if evidence.grade(channel) >= GOLDEN_GRADE
        ]

    def canonical(self) -> dict:
        """The fields that change a score, in a stable shape."""
        return {
            "id": self.id,
            "question": self.question,
            "answer": self.answer,
            "split": self.split,
            "evidence": sorted(evidence.canonical() for evidence in self.evidence),
        }


class ReferenceSet(_Strict):
    """The questions of one knowledge base, in file order."""

    questions: list[ReferenceQuestion] = Field(default_factory=list)

    def digest(self) -> str:
        """SHA-256 over the canonical questions, whatever their order."""
        canonical = sorted(
            (question.canonical() for question in self.questions),
            key=lambda question: question["id"],
        )
        text = json.dumps(canonical, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def check(self) -> "ReferenceSet":
        """Raise :class:`ReferenceError` on the first problem; return ``self``."""
        if not self.questions:
            raise ReferenceError("the file holds no question")
        counts = Counter(question.id for question in self.questions if question.id)
        duplicates = sorted(name for name, count in counts.items() if count > 1)
        if duplicates:
            raise ReferenceError(f"duplicate question id: {', '.join(duplicates)}")
        for question in self.questions:
            where = f"question {question.id}" if question.id else "a question"
            if not question.question.strip():
                raise ReferenceError(f"{where}: the question text is empty")
            if question.split and question.split not in SPLITS:
                raise ReferenceError(
                    f"{where}: split {question.split!r} is not dev or test"
                )
            if question.hash and not _HASH.match(question.hash):
                raise ReferenceError(
                    f"{where}: hash {question.hash!r} is not 12 lowercase hex"
                )
        return self

    def summary(self) -> dict:
        """Counts a person reads before a run."""
        return {
            "digest": self.digest(),
            "questions": len(self.questions),
            "splits": dict(
                sorted(Counter(q.split for q in self.questions if q.split).items())
            ),
            "channels": dict(
                sorted(
                    Counter(
                        channel
                        for question in self.questions
                        for evidence in question.evidence
                        for channel in evidence.grades
                    ).items()
                )
            ),
        }


def content_hash(question: str, quotes: list[str]) -> str:
    """12 hex characters over the normalized question and sorted quotes."""
    parts = [
        normalize(question),
        *sorted(normalize(quote) for quote in quotes if quote.strip()),
    ]
    text = "\x00".join(parts)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _legacy_error(path: Path, data: dict) -> ReferenceError:
    questions = data.get("questions") or []
    evidence = [
        item
        for question in questions
        if isinstance(question, dict)
        for item in question.get("evidence") or []
        if isinstance(item, dict)
    ]
    if data.get("version") == 1 or any(item.get("chunk") for item in evidence):
        return ReferenceError(
            f"{path}: version 1 reference set; only quoted evidence is read now"
        )
    return ReferenceError(
        f"{path}: single-document reference set; migrate it with "
        f"`uv run python -m scripts.migrate_questions_and_answers --file {path}`"
    )


def load_reference_set(path: Path) -> ReferenceSet:
    """Read and check the multi-document questions file at ``path``."""
    path = Path(path)
    if not path.is_file():
        raise ReferenceError(f"{path}: questions file not found")
    try:
        text = path.read_text(encoding="utf-8")
        documents = [
            document for document in yaml.safe_load_all(text) if document is not None
        ]
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        raise ReferenceError(f"{path}: not readable as YAML: {error}") from error
    if not documents:
        raise ReferenceError(f"{path}: the file holds no question")
    if (
        len(documents) == 1
        and isinstance(documents[0], dict)
        and "questions" in documents[0]
    ):
        raise _legacy_error(path, documents[0])
    questions = []
    for index, document in enumerate(documents, start=1):
        if not isinstance(document, dict):
            raise ReferenceError(f"{path}: document {index} is not a mapping")
        try:
            questions.append(ReferenceQuestion.model_validate(document))
        except ValidationError as error:
            raise ReferenceError(
                f"{path}: document {index} is not a valid question: {error}"
            ) from error
    try:
        return ReferenceSet(questions=questions).check()
    except ReferenceError as error:
        raise ReferenceError(f"{path}: {error}") from error


def _blocks(text: str) -> list[str]:
    return [block for block in _SPLIT.split(text) if block.strip()]


def _parse(block: str) -> object:
    try:
        return yaml.safe_load(block)
    except yaml.YAMLError as error:
        raise ReferenceError(f"not readable as YAML: {error}") from error


def _dump_question(question: ReferenceQuestion) -> str:
    data = question.model_dump()
    for key in ("id", "hash", "answer", "split"):
        if not data[key]:
            del data[key]
    for evidence in data["evidence"]:
        if not evidence["page"]:
            del evidence["page"]
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=88)


def _join(blocks: list[str]) -> str:
    cleaned = [block.strip("\n") for block in blocks if block.strip("\n")]
    return "\n---\n".join(cleaned) + "\n" if cleaned else ""


def _rebuild(block: str, question: ReferenceQuestion) -> str:
    """The dumped question, with the leading and trailing comments of ``block``.

    Comments attached to the fields of a changed document are lost; the ones
    around it, including a commented-out record just before or after it, stay.
    """
    lines = block.splitlines()
    start = 0
    while start < len(lines) and (
        not lines[start].strip() or lines[start].lstrip().startswith("#")
    ):
        start += 1
    end = len(lines)
    while end > start and (
        not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("#")
    ):
        end -= 1
    body = _dump_question(question).rstrip("\n").splitlines()
    return "\n".join([*lines[:start], *body, *lines[end:]]) + "\n"


def dump_reference_set(reference: ReferenceSet, path: Path) -> None:
    """Write ``reference``, keeping comments and untouched documents as they are.

    Every document of the existing file that parses as a question is paired, in
    order, with a question of ``reference``: an unchanged pair keeps its raw
    text (comments included), a changed one is re-dumped, and a comment-only
    block is preserved in place. Extra questions are appended.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    blocks = _blocks(path.read_text(encoding="utf-8")) if path.is_file() else []
    out: list[str] = []
    pending = list(reference.questions)
    for block in blocks:
        data = _parse(block)
        if not isinstance(data, dict):
            out.append(block)
            continue
        if not pending:
            continue
        new = pending.pop(0)
        try:
            old = ReferenceQuestion.model_validate(data)
        except ValidationError:
            out.append(_dump_question(new))
            continue
        out.append(block if old == new else _rebuild(block, new))
    out.extend(_dump_question(question) for question in pending)
    path.write_text(_join(out), encoding="utf-8")


def _with_hash(block: str, wanted: str) -> str:
    lines = block.rstrip("\n").splitlines()
    for index, line in enumerate(lines):
        if re.match(r"^hash:", line):
            lines[index] = f"hash: {wanted}"
            break
    else:
        lines.append(f"hash: {wanted}")
    return "\n".join(lines) + "\n"


def rehash_questions(path: Path, check: bool = False) -> list[dict]:
    """Recompute every hash, changing nothing else; returns what changed.

    With ``check``, nothing is written and the changes are only returned, so a
    caller can exit non-zero when the list is not empty.
    """
    path = Path(path)
    blocks = _blocks(path.read_text(encoding="utf-8"))
    changed: list[dict] = []
    out: list[str] = []
    for block in blocks:
        data = _parse(block)
        if not isinstance(data, dict):
            out.append(block)
            continue
        try:
            question = ReferenceQuestion.model_validate(data)
        except ValidationError as error:
            raise ReferenceError(f"not a valid question: {error}") from error
        wanted = content_hash(question.question, question.quotes)
        if question.hash == wanted:
            out.append(block)
            continue
        changed.append(
            {
                "id": question.id,
                "question": question.question,
                "before": question.hash,
                "after": wanted,
            }
        )
        out.append(_with_hash(block, wanted))
    if changed and not check:
        path.write_text(_join(out), encoding="utf-8")
    return changed
