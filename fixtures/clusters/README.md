# Clusters fixture

A small synthetic corpus for document clustering: two themes of three pages
each, one near-duplicate pair and three versions of one page, plus one orphan.

- Theme "retrieval": `pages/retrieval.md`, `pages/retrieval-copy.md` (a
  near-duplicate of `retrieval.md`) and `pages/filters.md`.
- Theme "deployment": `pages/deployment.md`, `pages/registry.md` and
  `pages/scaling.md`.
- Versions: `pages/release-notes-v1.md`, `-v2.md` and `-v3.md`, which share
  most of their words and should land in one group.
- Orphan: `pages/orphan.md`, far from everything, expected as noise.
- Pinned: `pages/pinned.md`, whose front matter sets `cluster: manual`, so the
  command skips it and reports it.

Provenance: written for this repository to exercise clustering; no external
source, no personal data. The pages are deliberately repetitive: the
`hashing` embedder used by the tests groups documents by shared words, and a
real embedder would group them by meaning.
