"""GFM footnotes for the Markdown chunker: take them out, then put them back.

A footnote is a ``[^label]`` call and a ``[^label]:`` definition, often written
far from the call. :func:`extract_footnotes` reads the raw Markdown, outside
fenced code, and takes out the definition of every note that is called, with
its indented continuation lines and paragraphs. :func:`notes_trailer` then
gives, for the text of one chunk, the ``Notes:`` block of the labels it calls,
so that the chunk keeps the qualifications of its own claims.

A note called by another called note counts as called. A definition that
nothing calls stays where it is written, and a call with no definition is left
as it is. A ``[^label]`` inside fenced code is not a call. This works on the raw
text because the ``markdown`` extension flattens fences and keeps definitions as
plain text, so code and definitions cannot be told apart after parsing.
"""

import re

from pydantic import BaseModel, Field

CALL = re.compile(r"\[\^([^\]\s]+)\](?!:)")
DEFINITION = re.compile(r"^ {0,3}\[\^([^\]\s]+)\]:[ \t]?(.*)$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
TRAILER = "Notes:"
DEFAULT_NOTE_WORDS = 60  # the most words of one note in a trailer


class Footnotes(BaseModel):
    """The notes taken out of a page, by label, and the labels called in prose."""

    notes: dict[str, str] = Field(default_factory=dict)
    called: set[str] = Field(default_factory=set)

    def __bool__(self) -> bool:
        return bool(self.notes)


def _definition_end(lines: list[str], start: int) -> int:
    """The index after the last line of the definition that opens at ``start``.

    A continuation line is indented. A blank line belongs to the note only when
    an indented line follows it, which opens another paragraph of the note.
    """
    end = start + 1
    while end < len(lines):
        line = lines[end]
        if line.strip() and line[:1] in (" ", "\t"):
            end += 1
            continue
        if not line.strip():
            ahead = end
            while ahead < len(lines) and not lines[ahead].strip():
                ahead += 1
            if ahead < len(lines) and lines[ahead][:1] in (" ", "\t"):
                end = ahead
                continue
        break
    return end


def extract_footnotes(body: str) -> tuple[str, Footnotes]:
    """Take the definitions of called notes out of ``body``.

    Returns the body without them and the notes, each as one line of text.
    """
    lines = body.splitlines(keepends=True)
    definitions: dict[str, tuple[int, int, str]] = {}
    prose: set[str] = set()
    fence: str | None = None
    index = 0
    while index < len(lines):
        line = lines[index].rstrip("\r\n")
        opening = FENCE.match(line)
        if fence is not None:
            if opening and opening.group(1)[0] == fence[0]:
                fence = None
            index += 1
            continue
        if opening:
            fence = opening.group(1)
            index += 1
            continue
        match = DEFINITION.match(line)
        if match:
            end = _definition_end([ln.rstrip("\r\n") for ln in lines], index)
            text = " ".join(
                [match.group(2)] + [ln.strip() for ln in lines[index + 1 : end]]
            )
            definitions.setdefault(match.group(1), (index, end, " ".join(text.split())))
            index = end
            continue
        prose.update(CALL.findall(line))
        index += 1
    called = _closure(
        prose, {label: text for label, (_, _, text) in definitions.items()}
    )
    drop: set[int] = set()
    notes: dict[str, str] = {}
    for label, (start, end, text) in definitions.items():
        if label in called:
            notes[label] = text
            drop.update(range(start, end))
    kept = "".join(line for number, line in enumerate(lines) if number not in drop)
    return kept, Footnotes(notes=notes, called=prose)


def _closure(labels: set[str], texts: dict[str, str]) -> set[str]:
    """``labels`` and every label their notes call, transitively."""
    seen: set[str] = set()
    todo = list(labels)
    while todo:
        label = todo.pop()
        if label in seen:
            continue
        seen.add(label)
        todo.extend(CALL.findall(texts.get(label, "")))
    return seen


def labels_in(text: str, footnotes: Footnotes) -> list[str]:
    """The labels with a note that ``text`` calls, and those their notes call.

    Each label comes once, in the order of its first call.
    """
    order: list[str] = []
    todo = [label for label in CALL.findall(text) if label in footnotes.notes]
    while todo:
        label = todo.pop(0)
        if label in order:
            continue
        order.append(label)
        todo.extend(
            nested
            for nested in CALL.findall(footnotes.notes[label])
            if nested in footnotes.notes
        )
    return order


def cap(text: str, words: int) -> str:
    """The first ``words`` words of ``text``."""
    return " ".join(text.split()[:words])


def notes_trailer(text: str, heading: str, footnotes: Footnotes, words: int) -> str:
    """The ``Notes:`` block for a chunk, or an empty string when it calls no note.

    The notes of calls in ``heading`` come first, since the heading rules the
    whole section, then those of ``text`` in the order of their first call.
    """
    labels = labels_in(heading + " " + text, footnotes)
    if not labels:
        return ""
    lines = [f"[^{label}]: {cap(footnotes.notes[label], words)}" for label in labels]
    return "\n\n" + TRAILER + "\n" + "\n".join(lines)
