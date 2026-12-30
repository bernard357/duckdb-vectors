# Clusters fixture

A small synthetic corpus to explore: two themes of three pages each, a page
about both, one near-duplicate pair, three versions of one page, and a page far
from the others.

- Theme "retrieval": `pages/retrieval.md`, `pages/retrieval-copy.md` (a
  near-duplicate of `retrieval.md`) and `pages/filters.md`.
- Theme "deployment": `pages/deployment.md`, `pages/registry.md` and
  `pages/scaling.md`.
- Both themes: `pages/runbook.md`, whose two sections belong to different
  clusters.
- Versions: `pages/release-notes-v1.md`, `-v2.md` and `-v3.md`, which share
  most of their words.
- Alone: `pages/orphan.md`, far from everything. Its chunks are in a cluster, as
  all the others: no chunk is left out.
- Attribute: `pages/pinned.md`, whose front matter sets `cluster: manual`. It is
  an ordinary attribute, which the index keeps.

Provenance: written for this repository to exercise clustering; no external
source, no personal data. The pages are deliberately repetitive: the
`hashing` embedder used by the tests groups passages by shared words, and a
real embedder would group them by meaning.
