"""A reference set: questions, answers and verified evidence, in a portable file.

``validation.json`` is the working file of one knowledge base: it carries the
pools, the cache keys and the log of every step that built it. A reference set
is what is left once a person has rated it: each question with its reference
answer, its stratum, its split, whether it is valid, and the passages graded
against it. It is one YAML file that travels with a corpus, under a licence,
so a third party can replay a campaign on the same questions::

    version: 1
    corpus: tagged
    licence: CC-BY-4.0
    provenance: {generated_by: ..., judged_by: ..., verified_by: ...}
    strata: [local, contextual]
    split: {dev_share: 0.3, seed: 0}
    questions:
      - id: local-1a2b3c
        question: How long does a refund take?
        answer: Thirty days from the purchase.
        stratum: local
        source: refund-policy.md
        split: test
        valid: true
        evidence:
          - {chunk: "refund-policy.md:0", grade: 2}

The golden chunks of a question are the evidence graded 1 or more. A question a
person has not rated (``valid`` left blank) is refused, and so is a valid
question without golden evidence: a reference set is the end of the manual
work, not a draft of it. :meth:`ReferenceSet.digest` is a SHA-256 over the
fields that change a score, so two files with the same digest give the same
results, whatever their order, comments or provenance.
"""

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from duckdb_vectors.evaluation.quotes import normalize
from duckdb_vectors.evaluation.validation import (
    Item,
    ValidationSet,
    split_digest,
)

GOLDEN_GRADE = 1
SPLITS = ("dev", "test")


class ReferenceError(ValueError):
    """The reference set cannot be used; the message names the question."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(_Strict):
    """One passage graded against a question: 0, 1 or 2.

    Version 1 names the passage by its chunk id; version 2 by its page and a
    quote of its text, so that any chunking of the pages can be scored.
    """

    chunk: str = ""
    page: str = ""
    quote: str = ""
    grade: int = Field(ge=0, le=2)

    @model_validator(mode="after")
    def _one_kind(self) -> "Evidence":
        if self.chunk and (self.page or self.quote):
            raise ValueError("evidence names a chunk or a page and a quote, not both")
        if not self.chunk:
            if not self.page.strip():
                raise ValueError("evidence needs a chunk, or a page and a quote")
            if not self.quote.strip():
                raise ValueError(f"evidence on {self.page} has an empty quote")
        return self

    @property
    def quoted(self) -> bool:
        return bool(self.quote)

    def canonical(self) -> tuple:
        if self.quoted:
            return (self.page, normalize(self.quote), self.grade)
        return (self.chunk, self.grade)


class ReferenceQuestion(_Strict):
    """One question of a reference set, with what a person verified."""

    id: str
    question: str
    answer: str = ""
    stratum: str
    source: str = ""
    split: str = ""
    valid: bool | None = None
    evidence: list[Evidence] = []
    alternatives: list[list[str]] = []

    @property
    def golden(self) -> list[str]:
        """The chunks graded 1 or more, in the order of the evidence."""
        return [e.chunk for e in self.evidence if e.grade >= GOLDEN_GRADE and e.chunk]

    @property
    def golden_quotes(self) -> list[Evidence]:
        """The quoted passages graded 1 or more, in the order of the evidence."""
        return [e for e in self.evidence if e.grade >= GOLDEN_GRADE and e.quoted]

    def canonical(self) -> dict:
        """The fields that change a score, in a stable shape."""
        return {
            "id": self.id,
            "question": self.question,
            "answer": self.answer,
            "stratum": self.stratum,
            "split": self.split,
            "valid": self.valid,
            "evidence": sorted(e.canonical() for e in self.evidence),
            "alternatives": sorted(sorted(group) for group in self.alternatives),
        }


class ReferenceSet(_Strict):
    """A portable, manually verified set of questions over one corpus."""

    version: Literal[1, 2] = 1
    corpus: str
    licence: str
    provenance: dict = {}
    strata: list[str] = []
    split: dict = {}
    questions: list[ReferenceQuestion] = []

    def digest(self) -> str:
        """SHA-256 over the questions, the strata and the split rule."""
        canonical = {
            "corpus": self.corpus,
            "strata": sorted(self.strata),
            "split": {
                key: self.split.get(key)
                for key in ("dev_share", "seed")
                if key in self.split
            },
            "questions": sorted(
                (q.canonical() for q in self.questions), key=lambda q: q["id"]
            ),
        }
        text = json.dumps(canonical, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def check(self) -> "ReferenceSet":
        """Raise :class:`ReferenceError` on the first problem; return ``self``."""
        if not self.licence.strip():
            raise ReferenceError("the reference set has no licence")
        if not self.questions:
            raise ReferenceError("the reference set holds no question")
        counts = Counter(q.id for q in self.questions)
        duplicates = sorted(name for name, count in counts.items() if count > 1)
        if duplicates:
            raise ReferenceError(f"duplicate question id: {', '.join(duplicates)}")
        strata = set(self.strata)
        for question in self.questions:
            where = f"question {question.id}"
            if question.valid is None:
                raise ReferenceError(
                    f"{where} is not rated: set valid to true or false"
                )
            if strata and question.stratum not in strata:
                raise ReferenceError(
                    f"{where}: unknown stratum {question.stratum!r}; "
                    f"declare it under strata ({', '.join(sorted(strata))})"
                )
            if question.split not in SPLITS:
                raise ReferenceError(
                    f"{where}: split {question.split!r} is not dev or test"
                )
            for evidence in question.evidence:
                if evidence.quoted != (self.version == 2):
                    kind = "quotes" if self.version == 2 else "chunk ids"
                    raise ReferenceError(
                        f"{where}: a version {self.version} set names its "
                        f"evidence by {kind}"
                    )
            golden = question.golden or question.golden_quotes
            if question.valid and not (golden or question.alternatives):
                raise ReferenceError(
                    f"{where} is valid but has no golden evidence "
                    f"(no passage graded {GOLDEN_GRADE} or more)"
                )
        return self

    def summary(self) -> dict:
        """Counts a person reads before a campaign: per split and stratum."""
        valid = [q for q in self.questions if q.valid]
        return {
            "corpus": self.corpus,
            "licence": self.licence,
            "digest": self.digest(),
            "questions": len(self.questions),
            "valid": len(valid),
            "splits": dict(sorted(Counter(q.split for q in valid).items())),
            "strata": dict(sorted(Counter(q.stratum for q in valid).items())),
        }


def load_reference_set(path: Path) -> ReferenceSet:
    """Read and check the reference set at ``path``."""
    path = Path(path)
    if not path.is_file():
        raise ReferenceError(f"{path}: reference set not found")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        raise ReferenceError(f"{path}: not readable as YAML: {error}") from error
    if not isinstance(data, dict):
        raise ReferenceError(f"{path}: a reference set is a mapping")
    try:
        reference = ReferenceSet.model_validate(data)
    except ValidationError as error:
        raise ReferenceError(f"{path}: not a valid reference set: {error}") from error
    try:
        return reference.check()
    except ReferenceError as error:
        raise ReferenceError(f"{path}: {error}") from error


def dump_reference_set(reference: ReferenceSet, path: Path) -> None:
    """Write ``reference`` as YAML, questions in the order they are held."""
    data = reference.model_dump()
    for question in data["questions"]:
        if not question["alternatives"]:
            del question["alternatives"]
    for question in data["questions"]:
        question["evidence"] = [
            {key: value for key, value in evidence.items() if value != ""}
            for evidence in question["evidence"]
        ]
    if reference.version == 2:
        header = (
            f"# Questions and answers of {reference.corpus}; "
            f"digest {reference.digest()}\n"
            "# Score them with `duckdb-vectors evaluate-retrieval` or\n"
            "# `evaluate-campaign`; check them with\n"
            "# `duckdb-vectors check-questions-and-answers`.\n"
        )
    else:
        header = (
            f"# Reference set of {reference.corpus}; digest {reference.digest()}\n"
            "# Replay it with `duckdb-vectors import-reference-set` or\n"
            "# `duckdb-vectors evaluate-campaign --reference-set`.\n"
        )
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=88)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(header + text, encoding="utf-8")


def to_validation(reference: ReferenceSet) -> ValidationSet:
    """The :class:`ValidationSet` that ``evaluate-retrieval`` scores.

    Only version 1 sets name chunks; a version 2 set is resolved against the
    chunks of a run by :func:`duckdb_vectors.evaluation.quotes.resolve`.
    """
    if reference.version != 1:
        raise ReferenceError(
            "a version 2 set quotes its evidence and has no chunk ids: "
            "score it with evaluate-retrieval or evaluate-campaign"
        )
    items = [
        Item(
            id=q.id,
            text=q.question,
            stratum=q.stratum,
            answer=q.answer,
            source=q.source,
            golden=q.golden,
            alternatives=q.alternatives,
            grades={e.chunk: e.grade for e in q.evidence},
            pooled=[e.chunk for e in q.evidence],
            split=q.split,
            valid=bool(q.valid),
        )
        for q in reference.questions
    ]
    validation = ValidationSet(corpus=reference.corpus, items=items)
    counts = Counter(item.split for item in items)
    validation.split = {
        **{
            k: reference.split[k] for k in ("dev_share", "seed") if k in reference.split
        },
        "digest": split_digest(validation),
        "dev": counts["dev"],
        "test": counts["test"],
    }
    validation.log(
        "import-reference-set",
        digest=reference.digest(),
        licence=reference.licence,
        questions=len(items),
    )
    return validation


def from_validation(
    validation: ValidationSet,
    licence: str,
    provenance: dict | None = None,
    strata: list[str] | None = None,
) -> ReferenceSet:
    """The reference set of a judged and split :class:`ValidationSet`.

    Every item is exported; the ones a person marked invalid keep
    ``valid: false``. Raises :class:`ReferenceError` when the set is not split
    yet, or when a valid item has no golden evidence.
    """
    if not validation.split:
        raise ReferenceError("the questions are not split: run split-questions first")
    questions = []
    for item in validation.items:
        grades = dict(item.grades)
        for chunk in item.golden:
            grades.setdefault(chunk, GOLDEN_GRADE)
        questions.append(
            ReferenceQuestion(
                id=item.id,
                question=item.text,
                answer=item.answer,
                stratum=item.stratum,
                source=item.source,
                split=item.split,
                valid=item.valid,
                evidence=[Evidence(chunk=c, grade=g) for c, g in grades.items()],
                alternatives=item.alternatives,
            )
        )
    found = sorted({q.stratum for q in questions})
    steps = sorted({step.get("step", "") for step in validation.steps} - {""})
    reference = ReferenceSet(
        corpus=validation.corpus,
        licence=licence,
        provenance=provenance if provenance is not None else {"steps": steps},
        strata=strata or found,
        split={
            k: validation.split[k]
            for k in ("dev_share", "seed")
            if k in validation.split
        },
        questions=questions,
    )
    return reference.check()
