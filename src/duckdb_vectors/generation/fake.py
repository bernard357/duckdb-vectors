"""The ``fake`` generation engine: a deterministic stand-in for a language model.

Set ``annotation.model: fake`` in the manifest, or pass ``--model fake``, to run
the whole curation path offline, at no cost: every prompt gets a well-formed
answer built from the text it is given. The answers are not meant to be good,
only shaped like real ones, so the path from the validation set to the evaluation
report can be checked end to end with no provider.
"""

import json
import re
from collections import Counter

from duckdb_vectors.generation.model import Usage

FAKE_MODEL = "fake"
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9-]{3,}")
_NAME = re.compile(r"\b[A-Z][a-z]{3,}\b")
_STOP = {"this", "that", "with", "from", "have", "will", "what", "which", "when"}


def _words(text: str) -> list[str]:
    return [w for w in _WORD.findall(text) if w.lower() not in _STOP]


def _between(text: str, start: str, end: str | None = None) -> str:
    tail = text.split(start, 1)[1] if start in text else text
    return tail.split(end, 1)[0] if end and end in tail else tail


def _main_name(text: str) -> str | None:
    names = Counter(_NAME.findall(text))
    return names.most_common(1)[0][0] if names else None


def fake_invoke(system: str, blocks: list[dict], max_tokens: int) -> str:
    """Answer each curation prompt in the shape it asks for."""
    text = "\n".join(block.get("text", "") for block in blocks)
    if "situate this chunk" in text or ("</document>" in text and "<chunk>" in text):
        page = _main_name(_between(text, "<document>", "</document>")) or "the page"
        chunk = _words(_between(text, "<chunk>", "</chunk>"))[:4]
        return f"Part of the {page} page, about {' '.join(chunk)}."
    if "reference answer taken from the passage" in text:
        words = _words(_between(text, "Passage:"))
        asked = re.search(r"Write (\d+) ", text)
        count = int(asked.group(1)) if asked else 2
        items = []
        for index in range(min(count, max(1, len(words) // 6))):
            pair = words[index * 3 : index * 3 + 2] or ["it"]
            items.append(
                {
                    "question": f"What is said about {' and '.join(pair)}?",
                    "answer": " ".join(words[index * 3 : index * 3 + 8]),
                }
            )
        return json.dumps({"items": items})
    if "passage A answers and passage B does not" in text:
        page = _main_name(_between(text, "Passage A", "Passage B")) or "this page"
        words = _words(_between(text, "Passage A:"))[:2] or ["it"]
        return json.dumps(
            {
                "question": f"For {page}, what about {' '.join(words)}?",
                "answer": " ".join(words),
            }
        )
    if "needs both the claim of the passage and the" in text:
        words = _words(_between(text, "Passage:", "Footnote [^"))[:2] or ["it"]
        note = _words(_between(text, "Footnote [^"))[:3] or ["it"]
        return json.dumps(
            {
                "question": f"What about {' '.join(words)} and {' '.join(note)}?",
                "answer": " ".join(note),
            }
        )
    if "Grade the passage" in text:
        question = set(
            w.lower() for w in _words(_between(text, "Question:", "Reference answer"))
        )
        passage = set(w.lower() for w in _words(_between(text, "Candidate passage")))
        shared = len(question & passage)
        grade = 2 if shared >= 3 else 1 if shared == 2 else 0
        return json.dumps({"grade": grade, "reason": f"{shared} shared words"})
    raise ValueError(f"the fake model does not know this prompt: {text[:80]!r}")


class FakeEngine:
    """The engine of the ``fake`` model: no network, no SDK, no usage."""

    usage: Usage | None = None

    def invoke(self, system: str, blocks: list[dict], max_tokens: int) -> str:
        """Answer one prompt with :func:`fake_invoke`."""
        return fake_invoke(system, blocks, max_tokens)
