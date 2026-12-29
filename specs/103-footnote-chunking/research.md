# Research: Footnote chunking

Decisions as built in #103, with the options that were weighed.

## Where to find footnotes

- **Decision**: parse the raw Markdown with regular expressions, outside fenced code, before the sections are split.
- **Rationale**: the `markdown` extension flattens fences and keeps definitions as plain text, so code and definitions cannot be told apart after parsing.
- **Alternatives considered**: the `footnotes` extension of `markdown`, which renders notes as HTML at the end of the page and loses the link to the section; a full CommonMark parser, rejected as a new runtime dependency.

## Where a note goes

- **Decision**: a `Notes:` trailer at the end of each window that calls the note, listing each label once, in order of first call, with the notes of heading calls first.
- **Rationale**: the note qualifies the claim that calls it, so it belongs to the same chunk; a trailer keeps the prose of the window unchanged.
- **Alternatives considered**: inline expansion at the call, which breaks sentences; a separate chunk per note linked by metadata, which keeps the call and the note apart at search time.

## How long a note may be

- **Decision**: cut each note to `note_words` words, 60 by default, and leave notes out of the word budget of a window.
- **Rationale**: a long note would otherwise push prose out of its window, and a note repeated in several chunks costs embedding space each time.
- **Alternatives considered**: no cap; counting notes in the budget. Other caps than 60 were not measured.

## Which notes are called

- **Decision**: a note called by a called note is called (transitive closure), and a note called in a heading goes to every chunk of the section. Calls with no definition and definitions with no call stay as written.
- **Rationale**: a note that cites another note is incomplete without it; a heading rules its whole section.
- **Alternatives considered**: direct calls only.

## Where the setting lives

- **Decision**: a `chunking` section of the manifest, read by every command that cuts pages through `chunking_of(ctx)`.
- **Rationale**: Principle II puts the settings of a knowledge base once in its manifest; a setting read by `index` and not by `annotate` would write contexts for sections the index does not have.
- **Alternatives considered**: a CLI flag per command.

## How to measure it

- **Decision**: footnote questions written from `keep` chunks, copied to the `attach` work folder with `import-questions --from`, pooled and judged again, then compared with `compare-results` by a paired bootstrap interval and a sign-flip test.
- **Rationale**: the questions must not depend on the option they measure, and a paired test on shared items removes the variance of the question set.
- **Alternatives considered**: separate question sets per chunking, which confuses the effect of the option with the effect of the questions.

## Which default

- **Decision**: `attach`, after the measure in `specs/103-footnote-chunking/footnotes-results-workbook.md`.
- **Rationale**: Pass@10 improved a little in every stratum but the contextual one; no stratum lost significantly, and sections made only of notes stop being indexed.
- **Alternatives considered**: keep `keep` as the default until a significant gain, rejected since the measure showed no loss.
