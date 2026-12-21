"""Build a validation set for a knowledge base: queries, reference answers and
judged golden chunks, split once into dev and test.

The set is built before any tag or context is derived, so tag design cannot leak
into it. Steps, each reading and extending ``validation.json`` of the work
folder:

* ``generate-questions --local``: questions written from one passage, answerable
  from it alone, with a reference answer. A control stratum where page context
  should not matter.
* ``generate-questions --contextual``: pairs of near-identical passages from
  different pages are mined from a baseline index, and a model writes, from the
  page of one of them, the question that only that one answers.
* ``generate-questions --footnote``: a model writes, from a passage that calls a
  footnote and from the text of that note, a question that needs both. The
  passages are cut with ``footnotes: keep``, so the questions do not depend on
  the footnotes option that they measure.
* ``import-questions --from``: the questions and the split of another work
  folder, to pool and judge them again for another chunking.
* ``import-questions``: real queries, one per line, from a text file.
* ``split-questions``: freeze a dev/test split by page (about 30% dev), with a
  digest.
* ``pool-passages``: the top results of several search systems for every query.
* ``judge-passages``: a model grades every pooled passage 0, 1 or 2 against the
  query and its reference answer, never seeing tags, contexts or the system.
  Golden chunks are the ones graded 1 or more.
* ``audit-judge``: a YAML sheet of a balanced sample for a person to grade,
  blind, and ``score-audit`` to measure the agreement of that person with the
  judge.

Answers are cached by content; every step records the label of its prompt, model
and usage in the file. A step runs the packaged prompt (``name.vN``) unless it is
given another one, such as a prompt of the manifest (``key@digest``).
"""

import datetime
import hashlib
import random
import re
import shutil
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import BaseModel

from duckdb_vectors import locator as locators
from duckdb_vectors.annotation.documents import split_front_matter
from duckdb_vectors.batch.queue import Deferred
from duckdb_vectors.chunkers.footnotes import CALL, extract_footnotes
from duckdb_vectors.embedders.registry import resolve_embedder
from duckdb_vectors.evaluation.support import (
    CachedEmbedder,
    build_index,
    read_json,
    write_json,
)
from duckdb_vectors.generation import (
    AnswerCache,
    Model,
    Prompt,
    parse_json_answer,
)
from duckdb_vectors.generation.prompts import prompt_for
from duckdb_vectors.models import Chunk

DEFAULT_BACKENDS = (
    "local:minishlab/potion-multilingual-128M",
    "local:BAAI/bge-small-en-v1.5",
)
MIN_WORDS = 60  # shorter passages make poor questions; set_min_words changes it
MAX_COPIED_RUN = 4
OPENING_CHARS = 800
POOL_DEPTH = 20
JUDGE_TOKENS = 400  # room for a reason in a wordy language
DEV_SHARE = 0.3
_WORD = re.compile(r"\w+", re.UNICODE)


class Item(BaseModel):
    """One validation query and everything known about its answer."""

    id: str
    text: str
    stratum: str  # local, contextual, real or native
    answer: str = ""
    source: str = ""  # page the question was written from, if any
    origin: list[str] = []  # chunk ids the question was written from
    confuser: str = ""  # chunk id of the look-alike passage (contextual)
    golden: list[str] = []
    alternatives: list[list[str]] = []
    pooled: list[str] = []
    grades: dict[str, int] = {}
    split: str = ""
    valid: bool = True
    note: str = ""  # footnote: the text of the note the question was written from
    source_grade: int | None = None  # footnote: its call and note, judged together


class ValidationSet(BaseModel):
    """The frozen evaluation set of one knowledge base."""

    corpus: str
    items: list[Item] = []
    steps: list[dict] = []
    split: dict = {}

    def by_id(self) -> dict[str, Item]:
        return {item.id: item for item in self.items}

    def log(self, step: str, **details: object) -> None:
        self.steps.append(
            {
                "step": step,
                "at": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
                **details,
            }
        )


def load_set(work: Path, corpus: str = "") -> ValidationSet:
    path = work / "validation.json"
    if path.exists():
        return ValidationSet.model_validate(read_json(path))
    return ValidationSet(corpus=corpus)


def save_set(work: Path, validation: ValidationSet) -> None:
    write_json(work / "validation.json", validation.model_dump())


def words(text: str) -> list[str]:
    return [word.lower() for word in _WORD.findall(text)]


def longest_copied_run(question: str, passage: str) -> int:
    """Longest run of consecutive words the question shares with the passage."""
    q, p = words(question), words(passage)
    positions: dict[str, list[int]] = {}
    for index, word in enumerate(p):
        positions.setdefault(word, []).append(index)
    best = 0
    for start in range(len(q)):
        for first in positions.get(q[start], []):
            length = 0
            while (
                start + length < len(q)
                and first + length < len(p)
                and q[start + length] == p[first + length]
            ):
                length += 1
            best = max(best, length)
    return best


def item_id(stratum: str, text: str) -> str:
    return f"{stratum}-{hashlib.sha256(text.encode()).hexdigest()[:10]}"


def eligible(chunks: list[Chunk]) -> list[Chunk]:
    return [c for c in chunks if len(c.text.split()) >= MIN_WORDS]


def opening(folder: Path, source: str) -> str:
    """The first characters of a page's body, to say what the page is about."""
    path = folder / locators.local_path(source)
    _, body = split_front_matter(path.read_text(encoding="utf-8"))
    return body.strip()[:OPENING_CHARS]


class Keeper:
    """Drops duplicates and questions that copy their passage, and counts why."""

    def __init__(self, validation: ValidationSet) -> None:
        self.seen = {" ".join(words(item.text)) for item in validation.items}
        self.report: Counter = Counter()

    def accept(self, question: str, passage: str) -> bool:
        self.report["questions"] += 1
        normalized = " ".join(words(question))
        if not normalized:
            self.report["empty"] += 1
            return False
        if normalized in self.seen:
            self.report["duplicates"] += 1
            return False
        if longest_copied_run(question, passage) > MAX_COPIED_RUN:
            self.report["copied_too_much"] += 1
            return False
        self.seen.add(normalized)
        self.report["kept"] += 1
        return True


def generate_local(
    validation: ValidationSet,
    chunks: list[Chunk],
    model: Model,
    cache: AnswerCache,
    size: int,
    per_chunk: int = 2,
    seed: int = 0,
    workers: int = 8,
    prompt: Prompt | None = None,
) -> dict:
    """Add local questions written from a seeded sample of passages."""
    prompt = prompt or prompt_for("generate-local-questions", None)
    pool = eligible(chunks)
    sample = random.Random(seed).sample(pool, min(size, len(pool)))

    def one(chunk: Chunk) -> list[dict]:
        key = cache.key(*prompt.cache_parts(), model.model_id, per_chunk, chunk.text)
        answer = cache.get(key)
        if answer is None:
            raw = model.text(
                prompt.system,
                prompt.render(passage=chunk.text, count=str(per_chunk)),
                800,
            )
            answer = cache.put(key, parse_json_answer(raw).get("items", []))
        return answer

    with ThreadPoolExecutor(workers) as executor:
        answers = list(executor.map(one, sample))
    keeper = Keeper(validation)
    for chunk, items in zip(sample, answers, strict=True):
        for entry in items:
            question = str(entry.get("question") or "").strip()
            if not keeper.accept(question, chunk.text):
                continue
            validation.items.append(
                Item(
                    id=item_id("local", question),
                    text=question,
                    stratum="local",
                    answer=str(entry.get("answer") or ""),
                    source=chunk.locator,
                    origin=[chunk.chunk_id],
                )
            )
    report = {"passages": len(sample), **keeper.report}
    validation.log("local", prompt=prompt.label, **report)
    return report


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = (sum(x * x for x in a) * sum(y * y for y in b)) ** 0.5
    return dot / norm if norm else 0.0


def mine_pairs(
    chunks: list[Chunk],
    backend: str,
    size: int,
    seed: int = 0,
    neighbours: int = 10,
) -> list[tuple[Chunk, Chunk, float]]:
    """The ``size`` most similar (passage, look-alike) pairs across pages.

    Seeds are a sample of twice ``size`` passages; each is searched in a
    baseline hybrid index of the folder, and its best-ranked passage from
    another page is its look-alike. Pairs are ranked by the cosine similarity of
    the two passages and the most similar are kept, one per page of the seed.
    """

    pool = eligible(chunks)
    seeds = random.Random(seed).sample(pool, min(2 * size, len(pool)))
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    embedder = CachedEmbedder(resolve_embedder(backend))
    pairs: list[tuple[Chunk, Chunk, float]] = []
    with tempfile.TemporaryDirectory() as directory:
        store = build_index(
            chunks, Path(directory) / "mine.duckdb", backend, embedder=embedder
        )
        for chunk in seeds:
            for hit in store.query(chunk.text, top_k=neighbours, hybrid=True):
                other = by_id.get(hit.chunk.chunk_id)
                if other is None or other.locator == chunk.locator:
                    continue
                if len(other.text.split()) < MIN_WORDS:
                    continue
                a, b = embedder.embed([chunk.text, other.text])
                pairs.append((chunk, other, cosine(a, b)))
                break
        store.close()
    pairs.sort(key=lambda pair: -pair[2])
    kept: list[tuple[Chunk, Chunk, float]] = []
    used: set[str] = set()
    for pair in pairs:
        if pair[0].locator in used:
            continue
        used.add(pair[0].locator)
        kept.append(pair)
        if len(kept) == size:
            break
    if len(kept) < size:  # fewer pages than wanted: allow a page twice
        for pair in pairs:
            if pair not in kept:
                kept.append(pair)
            if len(kept) == size:
                break
    return kept


def generate_contextual(
    validation: ValidationSet,
    folder: Path,
    chunks: list[Chunk],
    model: Model,
    cache: AnswerCache,
    size: int,
    backend: str = DEFAULT_BACKENDS[0],
    seed: int = 0,
    workers: int = 8,
    prompt: Prompt | None = None,
) -> dict:
    """Add context-dependent questions written from mined look-alike pairs."""
    prompt = prompt or prompt_for("generate-contextual-questions", None)
    pairs = mine_pairs(chunks, backend, size, seed)
    openings: dict[str, str] = {}

    def page_opening(source: str) -> str:
        if source not in openings:
            openings[source] = opening(folder, source)
        return openings[source]

    for chunk, other, _ in pairs:
        page_opening(chunk.locator)
        page_opening(other.locator)

    def one(pair: tuple[Chunk, Chunk, float]) -> dict:
        chunk, other, _ = pair
        values = {
            "page": openings[chunk.locator],
            "passage": chunk.text,
            "confuser_page": openings[other.locator],
            "confuser": other.text,
        }
        key = cache.key(*prompt.cache_parts(), model.model_id, *values.values())
        answer = cache.get(key)
        if answer is None:
            raw = model.text(prompt.system, prompt.render(**values), 600)
            answer = cache.put(key, parse_json_answer(raw))
        return answer

    with ThreadPoolExecutor(workers) as executor:
        answers = list(executor.map(one, pairs))
    keeper = Keeper(validation)
    declined = 0
    for (chunk, other, _), entry in zip(pairs, answers, strict=True):
        question = str(entry.get("question") or "").strip()
        if not question or question.lower() == "null":
            declined += 1
            continue
        if not keeper.accept(question, chunk.text):
            continue
        validation.items.append(
            Item(
                id=item_id("contextual", question),
                text=question,
                stratum="contextual",
                answer=str(entry.get("answer") or ""),
                source=chunk.locator,
                origin=[chunk.chunk_id],
                confuser=other.chunk_id,
            )
        )
    similarities = sorted(pair[2] for pair in pairs)
    report = {
        "pairs": len(pairs),
        "median_similarity": round(similarities[len(similarities) // 2], 3)
        if similarities
        else 0.0,
        "declined": declined,
        **keeper.report,
    }
    validation.log(
        "contextual",
        prompt=prompt.label,
        backend=backend,
        **report,
    )
    return report


def footnote_calls(
    folder: Path, chunks: list[Chunk]
) -> list[tuple[Chunk, Chunk, str, str]]:
    """``(calling chunk, defining chunk, label, note)`` for every called note.

    The chunker keeps definitions where they are written, so the definition
    of a note is in a chunk of its own page. A label is taken once per page,
    from its first calling chunk; a note with no defining chunk is left out.
    """
    by_source: dict[str, list[Chunk]] = {}
    for chunk in chunks:
        by_source.setdefault(chunk.locator, []).append(chunk)
    found = []
    for source, page_chunks in sorted(by_source.items()):
        path = folder / locators.local_path(source)
        if path.suffix.lower() not in (".md", ".markdown"):
            continue
        _, body = split_front_matter(path.read_text(encoding="utf-8"))
        _, footnotes = extract_footnotes(body)
        seen: set[str] = set()
        for chunk in page_chunks:
            for label in CALL.findall(chunk.text):
                if label in seen or label not in footnotes.notes:
                    continue
                marker = f"[^{label}]:"
                where = next((c for c in page_chunks if marker in c.text), None)
                if where is None:
                    continue
                seen.add(label)
                found.append((chunk, where, label, footnotes.notes[label]))
    return found


def generate_footnote(
    validation: ValidationSet,
    folder: Path,
    chunks: list[Chunk],
    model: Model,
    cache: AnswerCache,
    size: int,
    seed: int = 0,
    workers: int = 8,
    prompt: Prompt | None = None,
) -> dict:
    """Add footnote questions, each from a calling passage and its note.

    The origin of an item is the chunk of the call and the chunk of the
    definition, one chunk when they are the same, so the judge keeps the item
    when either answers it. Notes are sampled whether or not the call and the
    definition share a chunk, so the stratum is not biased towards the cases
    that the footnotes option changes.
    """
    prompt = prompt or prompt_for("generate-footnote-questions", None)
    calls = footnote_calls(folder, chunks)
    sample = random.Random(seed).sample(calls, min(size, len(calls)))
    openings: dict[str, str] = {}
    for chunk, _, _, _ in sample:
        if chunk.locator not in openings:
            openings[chunk.locator] = opening(folder, chunk.locator)

    def one(call: tuple[Chunk, Chunk, str, str]) -> dict:
        chunk, _, label, note = call
        values = {
            "page": openings[chunk.locator],
            "passage": chunk.text,
            "label": label,
            "note": note,
        }
        key = cache.key(*prompt.cache_parts(), model.model_id, *values.values())
        answer = cache.get(key)
        if answer is None:
            raw = model.text(prompt.system, prompt.render(**values), 600)
            answer = cache.put(key, parse_json_answer(raw))
        return answer

    with ThreadPoolExecutor(workers) as executor:
        answers = list(executor.map(one, sample))
    keeper = Keeper(validation)
    declined = 0
    for (chunk, where, label, note), entry in zip(sample, answers, strict=True):
        question = str(entry.get("question") or "").strip()
        if not question or question.lower() == "null":
            declined += 1
            continue
        if not keeper.accept(question, chunk.text + "\n" + note):
            continue
        validation.items.append(
            Item(
                id=item_id("footnote", question),
                text=question,
                stratum="footnote",
                answer=str(entry.get("answer") or ""),
                source=chunk.locator,
                origin=list(dict.fromkeys([chunk.chunk_id, where.chunk_id])),
                note=f"[^{label}]: {note}",
            )
        )
    report = {"calls": len(calls), "sampled": len(sample), "declined": declined}
    report.update(keeper.report)
    validation.log("footnote", prompt=prompt.label, **report)
    return report


def import_set(validation: ValidationSet, other: ValidationSet) -> dict:
    """Copy the items and the frozen split of ``other`` into an empty set.

    Pool, grades, golden chunks and origin are reset: they name the chunks of
    another chunking. Raises ``ValueError`` when ``validation`` has items.
    """
    if validation.items:
        raise ValueError("the work folder already has questions")
    for item in other.items:
        validation.items.append(
            item.model_copy(
                update={
                    "origin": [],
                    "confuser": "",
                    "golden": [],
                    "alternatives": [],
                    "pooled": [],
                    "grades": {},
                    "valid": True,
                }
            )
        )
    validation.split = dict(other.split)
    report = {"items": len(validation.items), "split": validation.split.get("digest")}
    validation.log("import-set", corpus=other.corpus, **report)
    return report


def copy_cache(source: Path, folder: Path) -> int:
    """Copy the answers cached in work folder ``source`` into ``folder``.

    The cache is keyed on the prompt, the model and the texts, so a passage
    that two chunkings share is judged once. Entries already in ``folder`` are
    kept. Returns the number of entries copied.
    """
    origin = source / "cache" / "validation"
    if not origin.is_dir():
        return 0
    target = folder / "cache" / "validation"
    target.mkdir(parents=True, exist_ok=True)
    copied = 0
    for entry in origin.glob("*.json"):
        destination = target / entry.name
        if not destination.exists():
            shutil.copyfile(entry, destination)
            copied += 1
    return copied


def import_queries(validation: ValidationSet, lines: list[str]) -> dict:
    """Add real queries, one per non-empty line; duplicates are dropped."""
    keeper = Keeper(validation)
    for line in lines:
        question = line.strip()
        if not question or not keeper.accept(question, ""):
            continue
        validation.items.append(
            Item(id=item_id("real", question), text=question, stratum="real")
        )
    report = dict(keeper.report)
    validation.log("import", **report)
    return report


def assign_split(key: str, dev_share: float, seed: int) -> str:
    digest = hashlib.sha256(f"{seed}|{key}".encode()).hexdigest()
    return "dev" if int(digest[:8], 16) / 0xFFFFFFFF < dev_share else "test"


def split_digest(validation: ValidationSet) -> str:
    rows = sorted(f"{item.id}={item.split}" for item in validation.items)
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()[:16]


def freeze_split(
    validation: ValidationSet,
    dev_share: float = DEV_SHARE,
    seed: int = 0,
    force: bool = False,
) -> dict:
    """Assign every item to dev or test by its page, once.

    Items of one page share a split, so no page is in both. An item without a
    page (a real query) is assigned by its own text. Refuses to change a frozen
    split unless ``force``; new items join by the same rule.
    """
    if validation.split and not force:
        frozen = validation.split
        if frozen["dev_share"] != dev_share or frozen["seed"] != seed:
            raise ValueError("the split is frozen; pass --force to redo it")
    for item in validation.items:
        if not item.split or force:
            item.split = assign_split(item.source or item.text, dev_share, seed)
    counts = Counter(item.split for item in validation.items)
    validation.split = {
        "dev_share": dev_share,
        "seed": seed,
        "digest": split_digest(validation),
        "dev": counts["dev"],
        "test": counts["test"],
    }
    validation.log("split", **validation.split)
    return validation.split


def pool(
    validation: ValidationSet,
    chunks: list[Chunk],
    backends: list[str],
    prefix_fields: list[str] | None = None,
    depth: int = POOL_DEPTH,
    suffix_fields: list[str] | None = None,
) -> dict:
    """Pool the top ``depth`` of every system for every item.

    Systems: each backend, vector-only and hybrid, with no projection and, when
    ``prefix_fields`` or ``suffix_fields`` are given, with them in the
    embedding and the keyword index. The item's origin chunks are always in the
    pool.
    """

    systems = 0
    pooled: dict[str, dict[str, None]] = {
        item.id: dict.fromkeys(item.origin) for item in validation.items
    }
    variants: list[tuple[list[str], list[str], bool]] = [([], [], False)]
    if prefix_fields or suffix_fields:
        variants.append((prefix_fields or [], suffix_fields or [], True))
    with tempfile.TemporaryDirectory() as directory:
        for backend in backends:
            embedder = CachedEmbedder(resolve_embedder(backend))
            for index, (prefix, suffix, bm25) in enumerate(variants):
                db = Path(directory) / f"{abs(hash(backend))}-{index}.duckdb"
                store = build_index(chunks, db, backend, prefix, suffix, bm25, embedder)
                for hybrid in (False, True):
                    systems += 1
                    for item in validation.items:
                        hits = store.query(item.text, top_k=depth, hybrid=hybrid)
                        for hit in hits:
                            pooled[item.id][hit.chunk.chunk_id] = None
                store.close()
    sizes = []
    for item in validation.items:
        item.pooled = list(pooled[item.id])
        sizes.append(len(item.pooled))
    report = {
        "systems": systems,
        "depth": depth,
        "backends": backends,
        "prefix_fields": prefix_fields or [],
        "suffix_fields": suffix_fields or [],
        "median_pool": sorted(sizes)[len(sizes) // 2] if sizes else 0,
    }
    validation.log("pool", **report)
    return report


_GRADE = re.compile(r'"grade"\s*:\s*([0-2])')


def judge_answer(raw: str) -> dict:
    """The judge's answer as a mapping, even when it was cut off.

    A long reason, as in French, can run past the token limit and leave the
    JSON unclosed. The grade comes first, so it is read on its own then, with
    an empty reason. Raises ``ValueError`` when there is no grade at all.
    """
    try:
        return parse_json_answer(raw)
    except ValueError:
        match = _GRADE.search(raw)
        if match is None:
            raise
        return {"grade": int(match.group(1)), "reason": ""}


def judge(
    validation: ValidationSet,
    chunks: list[Chunk],
    model: Model,
    cache: AnswerCache,
    workers: int = 8,
    keep_native: bool = True,
    prompt: Prompt | None = None,
) -> dict:
    """Grade every pooled passage and derive golden chunks.

    Golden chunks are those graded 1 or 2. A generated item whose origin passage
    is graded 0 is marked invalid, since its own passage does not answer it. A
    footnote item is written from two passages, a call and its note, that by
    design do not answer it alone: the calling passage and the full note are
    judged together once, as ``source_grade``, and the item is valid when that
    grade is 1 or more. The note is taken from the item, since a window can cut
    it off in the chunk that defines it.
    Validity is derived again from the grades on every run. An
    item with native golden chunks (from a public dataset) keeps them when
    ``keep_native``; the judged ones are recorded in ``grades`` for a
    sensitivity analysis.
    """
    prompt = prompt or prompt_for("judge-passage-relevance", None)
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    tasks = [
        (item, chunk_id)
        for item in validation.items
        for chunk_id in item.pooled
        if chunk_id not in item.grades and chunk_id in by_id
    ]

    def grade(item: Item, page: str, passage: str) -> int | None:
        values = {
            "question": item.text,
            "answer": item.answer,
            "page": page,
            "passage": passage,
        }
        key = cache.key(*prompt.cache_parts(), model.model_id, *values.values())
        answer = cache.get(key)
        if answer is None:
            try:
                raw = model.text(prompt.system, prompt.render(**values), JUDGE_TOKENS)
            except Deferred:
                return None  # queued for a batch job
            answer = cache.put(key, judge_answer(raw))
        value = int(answer.get("grade", 0))
        return value if value in (0, 1, 2) else 0

    def one(task: tuple[Item, str]) -> int | None:
        item, chunk_id = task
        chunk = by_id[chunk_id]
        return grade(item, chunk.locator, chunk.text)

    def together(item: Item) -> int | None:
        call = by_id[item.origin[0]]
        texts = [by_id[c].text for c in item.origin]
        if item.note:
            texts = [call.text, item.note]
        return grade(item, call.locator, "\n\n".join(texts))

    pairs = [
        item
        for item in validation.items
        if item.stratum == "footnote"
        and item.origin
        and (len(item.origin) > 1 or item.note)
        and item.source_grade is None
        and all(c in by_id for c in item.origin)
    ]
    with ThreadPoolExecutor(workers) as executor:
        grades = list(executor.map(one, tasks))
        sources = list(executor.map(together, pairs))
    deferred = sum(g is None for g in grades) + sum(g is None for g in sources)
    if deferred:
        return {"judged": len(tasks) - deferred, "deferred": deferred}
    for item, value in zip(pairs, sources, strict=True):
        item.source_grade = value
    for (item, chunk_id), graded in zip(tasks, grades, strict=True):
        assert graded is not None  # deferred grades returned above
        item.grades[chunk_id] = graded
    invalid = 0
    for item in validation.items:
        judged = [cid for cid in item.pooled if item.grades.get(cid, 0) >= 1]
        if item.stratum == "native" and keep_native:
            continue
        if item.source_grade is not None:
            answered = item.source_grade >= 1
        else:
            answered = not item.origin or any(
                item.grades.get(c, 0) >= 1 for c in item.origin
            )
        if not answered:
            invalid += 1
        item.golden = judged
        item.valid = answered and bool(judged)
    golden_sizes = sorted(len(item.golden) for item in validation.items if item.valid)
    report = {
        "judged": len(tasks),
        "judged_together": len(pairs),
        "graded": dict(Counter(grades)),
        "invalid_items": invalid,
        "items_without_golden": sum(1 for i in validation.items if not i.golden),
        "median_golden": golden_sizes[len(golden_sizes) // 2] if golden_sizes else 0,
        "usage": model.usage.report(),
    }
    validation.log("judge", prompt=prompt.label, **report)
    return report


AUDIT_COLUMNS = [
    "item",
    "stratum",
    "question",
    "reference_answer",
    "chunk",
    "page",
    "passage",
    "judge_grade",
    "human_grade",
    "question_valid",
]


def audit_rows(
    validation: ValidationSet,
    chunks: list[Chunk],
    size: int = 60,
    per_item: int = 3,
    seed: int = 0,
) -> list[dict]:
    """A balanced sample for a person to grade, without the judge's grades.

    ``size`` items, spread evenly over the strata; per item, its origin chunk,
    a pooled chunk the judge kept and one it rejected. The judge's grade goes in
    a column the person should hide while grading.
    """
    rng = random.Random(seed)
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    strata: dict[str, list[Item]] = {}
    for item in validation.items:
        if item.grades:
            strata.setdefault(item.stratum, []).append(item)
    share = max(1, size // max(1, len(strata)))
    picked: list[Item] = []
    for items in strata.values():
        picked += rng.sample(items, min(share, len(items)))
    rows = []
    for item in picked:
        kept = [c for c in item.pooled if item.grades.get(c, 0) >= 1]
        rejected = [c for c in item.pooled if item.grades.get(c, -1) == 0]
        chosen = list(dict.fromkeys(item.origin[:1]))
        for group in (kept, rejected):
            rest = [c for c in group if c not in chosen]
            if rest:
                chosen.append(rng.choice(rest))
        for chunk_id in chosen[:per_item]:
            chunk = by_id.get(chunk_id)
            if chunk is None:
                continue
            rows.append(
                {
                    "item": item.id,
                    "stratum": item.stratum,
                    "question": item.text,
                    "reference_answer": item.answer,
                    "chunk": chunk_id,
                    "page": chunk.locator,
                    "passage": chunk.text,
                    "judge_grade": item.grades.get(chunk_id, ""),
                    "human_grade": "",
                    "question_valid": "",
                }
            )
    return rows


AUDIT_HEADER = """\
Audit of the relevance judge. Grade each passage blind, then run the kappa step.

human_grade: 2 if the passage answers the question, 1 if it answers part of
it or gives evidence needed for the answer, 0 if it does not help.
question_valid: yes if a real user of this knowledge base would ask the
question, no otherwise. The reference answer is what the question was written
from; a passage need not repeat it word for word.
"""
AUDIT_HINTS = {"question_valid": "yes or no", "human_grade": "0, 1 or 2"}


def audit_sheet(rows: list[dict]) -> list[dict]:
    """The blind sheet: one record per question, with its passages to grade."""
    records: dict[str, dict] = {}
    for row in rows:
        record = records.setdefault(
            row["item"],
            {
                "item": row["item"],
                "stratum": row["stratum"],
                "question": row["question"],
                "reference_answer": row["reference_answer"],
                "question_valid": None,
                "passages": [],
            },
        )
        record["passages"].append(
            {
                "human_grade": None,
                "chunk": row["chunk"],
                "page": row["page"],
                "passage": row["passage"],
            }
        )
    return list(records.values())


def sheet_rows(records: list[dict]) -> list[dict]:
    """The graded sheet back as rows of ``item``, ``chunk`` and the grades."""
    return [
        {
            "item": record["item"],
            "chunk": passage["chunk"],
            "human_grade": passage.get("human_grade"),
            "question_valid": record.get("question_valid"),
        }
        for record in records
        for passage in record.get("passages") or []
    ]


def _filled(value: object) -> bool:
    return value is not None and str(value).strip() != ""


def cohen_kappa(a: list[int], b: list[int]) -> float:
    """Cohen's kappa of two raters over the same items."""
    if not a or len(a) != len(b):
        raise ValueError("kappa needs two rating lists of the same, non-zero length")
    labels = sorted(set(a) | set(b))
    total = len(a)
    observed = sum(1 for x, y in zip(a, b, strict=True) if x == y) / total
    expected = sum((a.count(lab) / total) * (b.count(lab) / total) for lab in labels)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def agreement(rows: list[dict]) -> dict:
    """Judge-versus-person agreement from a graded audit sheet.

    A row that the judge did not grade, such as a passage pooled out after the
    sheet was written, is counted in `unjudged` and left out of kappa.
    """
    graded = [r for r in rows if _filled(r.get("human_grade"))]
    both = [r for r in graded if _filled(r.get("judge_grade"))]
    judge_grades = [int(r["judge_grade"]) for r in both]
    human = [int(r["human_grade"]) for r in both]
    validity = [
        str(r["question_valid"]).strip().lower() in ("1", "yes", "y", "true")
        for r in {
            r["item"]: r for r in graded if _filled(r.get("question_valid"))
        }.values()
    ]
    return {
        "rows": len(both),
        "unjudged": len(graded) - len(both),
        "kappa_graded": round(cohen_kappa(judge_grades, human), 3),
        "kappa_binary": round(
            cohen_kappa(
                [int(g >= 1) for g in judge_grades], [int(g >= 1) for g in human]
            ),
            3,
        ),
        "questions_rated": len(validity),
        "questions_valid": round(sum(validity) / len(validity), 3)
        if validity
        else None,
    }


def set_min_words(count: int) -> None:
    """Set the shortest passage that a question is written from."""
    global MIN_WORDS
    MIN_WORDS = count
