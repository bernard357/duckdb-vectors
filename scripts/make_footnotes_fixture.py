"""Generate the lorem ipsum page that exercises footnote chunking.

Run once (committed output lives at ``fixtures/markdown/footnotes.md``). The
text comes from Faker's lorem provider under a fixed seed, so the page holds no
copyrighted text and a re-run writes the same bytes. Each note carries one
distinctive token (``notealpha``, ``notebravo``...) that tests and the
demonstration search for, since lorem ipsum repeats the same words everywhere.

The page covers every edge case of the footnotes option: a note shared by two
sections, a note called twice in one paragraph, a call in a heading, a call
with no definition, a definition with no call, a multi-paragraph note, a note
that calls another note, a call and a ``#`` comment in fenced code, definitions
grouped at the end of a section, and a section made only of definitions.

Usage (from the repo root, with the dev extra installed):

    $ .venv/bin/python scripts/make_footnotes_fixture.py
"""

from pathlib import Path

from faker import Faker

OUT = Path(__file__).resolve().parent.parent / "fixtures" / "markdown" / "footnotes.md"
SEED = 103


def render(fake: Faker) -> str:
    """The fixture page, drawn from ``fake`` in a fixed order."""

    def para(sentences: int = 4) -> str:
        return fake.paragraph(nb_sentences=sentences, variable_nb_sentences=False)

    def words(count: int) -> str:
        return " ".join(fake.words(nb=count))

    return f"""---
title: Footnote edge cases
---

# Footnote edge cases

## Shared and repeated notes

{para()} Prima[^shared] {words(6)}.

{para()} Bis[^twice] {words(5)} iterum[^twice] {words(5)}.

{para()} Nusquam[^ghost] {words(6)}.

[^shared]: notealpha {words(10)}.
[^twice]: notebravo {words(10)}.
[^orphan]: notecharlie {words(10)}.

## Heading with a note[^head]

{para()} Longa[^long] {words(6)}.

{para()} Exterior[^outer] {words(6)}.

{para()} Rursus[^shared] {words(6)}.

```python
# {words(4)} [^code]
value = 1
```

[^long]: noteecho {words(12)}.
    {words(12)}.

    {words(5)} noteecholater {words(8)}.
[^outer]: notefoxtrot {words(8)}, see[^inner].
[^code]: notehotel {words(10)}.

## Plain section

{para(6)}

## Notes

[^head]: notedelta {words(10)}.
[^inner]: notegolf {words(10)}.
"""


def main() -> None:
    fake = Faker("la")
    Faker.seed(SEED)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(fake), encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
