"""Generate the lorem ipsum page that exercises the chunking strategies of #104.

Run once (committed output lives at ``fixtures/markdown/deep-headings.md``). The
text comes from Faker's lorem provider under a fixed seed, so the page holds no
copyrighted text and a re-run writes the same bytes.

The page has the shapes of a book transcoded to Markdown: no H1 (the title is
in the front matter), a skipped heading level, ``#`` comment lines in fenced
code that a naive parser takes for headings, a section over 1,000 words made
of several paragraphs, and a run of tiny sibling sections.

Usage (from the repo root, with the dev extra installed):

    $ .venv/bin/python -m scripts.make_deep_headings_fixture
"""

from pathlib import Path

from faker import Faker

OUT = (
    Path(__file__).resolve().parent.parent
    / "fixtures"
    / "markdown"
    / "deep-headings.md"
)
SEED = 104


def render(fake: Faker) -> str:
    """The fixture page, drawn from ``fake`` in a fixed order."""

    def para(sentences: int = 5) -> str:
        return fake.paragraph(nb_sentences=sentences, variable_nb_sentences=False)

    def words(count: int) -> str:
        return " ".join(fake.words(nb=count))

    long_section = "\n\n".join(para(12) for _ in range(16))
    tiny = "\n\n".join(
        f"##### Tiny {name}\n\n{fake.sentence(nb_words=8)}"
        for name in ("alpha", "bravo", "charlie", "delta", "echo")
    )
    return f"""---
title: Deep headings
---

## Introduction

{para()}

{para()}

#### Skipped level

{para()}

```python
# {words(4)}
# {words(3)}
value = 1
```

{para(3)}

## Long chapter

### Long section

{long_section}

### Tiny siblings

{para(2)}

{tiny}

## Closing

{para()}
"""


def main() -> None:
    fake = Faker("la")
    Faker.seed(SEED)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(fake), encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
