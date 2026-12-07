# Feature Specification: SKOS concepts in the knowledge base

**Feature Branch**: `109-skos-concepts`

**Created**: 2026-12-07

**Status**: Draft

**Sources**: #109; builds on #108 (section attributes and placed projection); `documentation/tags-reference.md`; the SKOS workbook of the engineering brain

## User Scenarios & Testing

### User Story 1 - A knowledge base starts a concept scheme (Priority: P1)

The knowledge manager runs `init-skos` in a knowledge base. It writes `skos.ttl`, a SKOS concept scheme with a `urn:local:<name>:` namespace and one example concept, and `skos.yaml`, the policy of the scheme: namespace, default language, required properties, allowed relations and depth limit. It adds `skos.scheme` to the manifest. People then extend the scheme by hand, and review it like code.

**Why this priority**: Every other story reads the scheme.

**Independent Test**: Run `init-skos` in a folder with a manifest, then read both files and the manifest.

**Acceptance Scenarios**:

1. **Given** a knowledge base with a manifest and no scheme, **When** `init-skos` runs, **Then** `skos.ttl` and `skos.yaml` are written at the root of the knowledge base, the manifest gains `skos.scheme: skos.ttl`, and the scheme parses [FR-016, FR-017].
2. **Given** a knowledge base that already has `skos.ttl` or `skos.yaml`, **When** `init-skos` runs, **Then** it refuses and changes no file [FR-016].
3. **Given** a scheme path in `--skos-scheme`, in `DUCKDB_VECTORS_SKOS_SCHEME` and in the manifest, **When** the settings resolve, **Then** the flag wins, then the environment, then the manifest; a manifest path is relative to the manifest folder [FR-018].
4. **Given** a knowledge base with a scheme, **When** `index` runs, **Then** neither `skos.ttl` nor `skos.yaml` is indexed [FR-019].

---

### User Story 2 - Pages are annotated with concepts (Priority: P1)

`annotate` finds the concepts of the scheme in each section of each Markdown page and in each page of each PDF file, by their preferred, alternative and hidden labels, and writes their identifiers to the sidematter, under `sections.<path>.skos.subject` or `pages.<n>.skos.subject`. People may add page-level subjects under `skos.subject`. No model runs for this, and every run refreshes the subjects.

**Why this priority**: Without subjects there is nothing to project or to draw.

**Independent Test**: Run `annotate --model fake` on `fixtures/skos/` and compare the sidematter files with the expected ones.

**Acceptance Scenarios**:

1. **Given** a section that says "Duck DB", **When** `annotate` runs, **Then** its sidematter entry holds `skos.subject: [kb:duckdb]`, written as a prefixed name of the scheme [FR-020, FR-021].
2. **Given** a section that holds both "DuckDB" and "DuckDB extension", where both are labels, **When** `annotate` runs, **Then** the longer label is matched where it occurs and the shorter one elsewhere, case-insensitive, on word boundaries [FR-021].
3. **Given** a label that two concepts share, **When** `annotate` runs, **Then** it is reported once and matches neither concept [FR-022].
4. **Given** a page whose front matter sets `sections.<path>.skos.subject`, **When** `annotate` runs, **Then** the sidematter holds no subject for that section, and the front matter prevails [FR-023].
5. **Given** an unchanged folder, **When** `annotate` runs twice, **Then** the second run changes no file [FR-024].
6. **Given** a label edited in the scheme, **When** `annotate --check` runs, **Then** it lists the pages whose stored subjects differ from what the scheme and the page give now; after `annotate` it lists none [FR-025].

---

### User Story 3 - Concepts are projected into the embedded text (Priority: P1)

When a scheme is set, the index resolves the subjects of every chunk against it, into a reserved `skos` mapping of the chunk metadata: `subject`, `labels`, `broader`, `narrower` and `related`. The knowledge manager projects them with `prefix.fields` and `suffix.fields`, such as `concepts: $.skos.labels[*]` and `broader: $.skos.broader[*]`, so a chunk about DuckDB is also found by a question about databases.

**Why this priority**: This is the retrieval gain that motivates the feature.

**Independent Test**: Index `fixtures/skos/` with `fixtures/skos/skos-hierarchy.yaml` and search for "database".

**Acceptance Scenarios**:

1. **Given** a page-level subject and a section subject, **When** the page is chunked, **Then** the chunks of the section carry both subjects, and the chunks of other sections carry the page-level subject [FR-026].
2. **Given** a chunk whose subject is `kb:duckdb`, **When** it is indexed, **Then** `skos.labels` lists "DuckDB" and "Duck DB", `skos.broader` lists "database", `skos.related` lists "Parquet", and no hidden label appears [FR-027].
3. **Given** `prefix.fields: ["concepts: $.skos.labels[*]"]` and `suffix.fields: ["broader: $.skos.broader[*]"]`, **When** the chunk is embedded, **Then** the embedded text holds `concepts: DuckDB, Duck DB` before the body and `broader: database` after it [FR-028].
4. **Given** an edited label, **When** `index` runs again, **Then** only the chunks whose concepts carry this label are embedded again [FR-029].
5. **Given** no scheme set, **When** `index` runs, **Then** chunks carry no resolved labels, and an index built before this feature is unchanged [FR-030].
6. **Given** a subject that the scheme does not define, **When** `index` runs, **Then** it is kept in `skos.subject`, adds no label, and is reported once per document [FR-027].

---

### User Story 4 - The knowledge base is a graph (Priority: P2)

The index also writes the concepts, the edges between concepts and the links from chunks to concepts into tables of the same database file. `graph` exports the concept tree and the page-to-concept links, as Mermaid for a quick picture or as Turtle for other RDF tools.

**Why this priority**: It serves navigation and validation, after retrieval.

**Independent Test**: Index `fixtures/skos/`, query the tables, and run `graph --format mermaid` and `graph --format turtle`.

**Acceptance Scenarios**:

1. **Given** an indexed knowledge base with a scheme, **When** the tables are queried, **Then** `concepts` holds one row per concept, `concept_edges` one row per `broader` and `related` edge, and `chunk_subjects` one row per chunk and concept [FR-031].
2. **Given** a broad concept, **When** a recursive query walks `concept_edges`, **Then** it returns the chunks of the concept and of its descendants [FR-031].
3. **Given** a page removed from the folder, **When** `index` runs again, **Then** its rows are gone from `chunk_subjects` [FR-031].
4. **Given** `graph --format mermaid`, **When** it runs, **Then** it prints a flowchart with one node per concept, one arrow per `broader` edge, and one link per page and concept [FR-032].
5. **Given** `graph --format turtle`, **When** the output is parsed, **Then** it holds the concepts and one `dct:subject` triple per page and concept [FR-032].

---

### User Story 5 - A broken scheme does not reach the embeddings (Priority: P2)

`init-skos --check` and `status` validate the scheme against its policy: missing preferred label, two preferred labels in one language, concept outside the scheme, relation that the policy does not allow, cycle of `broader`, depth over the limit. `annotate` and `index` refuse a scheme that does not parse, and warn on the other findings.

**Why this priority**: A scheme is edited by hand; mistakes must be visible before they cost a reindex.

**Independent Test**: Run `init-skos --check` on each scheme of `fixtures/skos/invalid/`.

**Acceptance Scenarios**:

1. **Given** a scheme with a cycle, a concept without a preferred label, or two preferred labels in one language, **When** `init-skos --check` runs, **Then** it lists each finding with the concept and exits with status 1; a clean scheme exits with status 0 [FR-033].
2. **Given** a scheme that does not parse, **When** `annotate` or `index` runs, **Then** it fails with the file, the line and the parser message [FR-034].
3. **Given** a knowledge base with a scheme, **When** `status` runs, **Then** it reports the scheme path, the count of concepts and the findings [FR-033].
4. **Given** the `skos` extra is not installed, **When** a command needs the scheme, **Then** it fails with a message that names the extra [FR-035].

### Edge Cases

- A page with no subject gets no `skos` labels, and its chunks project nothing for them.
- A label inside fenced code is matched like any other text: the scheme is the filter, not the syntax.
- A section with a subject that the front matter of the page sets at page level keeps it, with the section subjects added.
- A concept with no label in the default language falls back to its label with no language tag, then to any label.
- A hidden label matches text but is never projected nor exported as a node label.
- A scheme edit that changes no label of a used concept changes no etag.

## Requirements

### Functional Requirements

- **FR-016**: `init-skos` MUST write `skos.ttl` and `skos.yaml` at the root of the knowledge base, and MUST refuse when either exists.
- **FR-017**: `init-skos` MUST set `skos.scheme` in the manifest, keeping its other content and comments.
- **FR-018**: `skos_scheme` MUST resolve from `--skos-scheme`, then `DUCKDB_VECTORS_SKOS_SCHEME`, then `skos.scheme` of the manifest, resolved against the manifest folder.
- **FR-019**: The scheme and its policy MUST never be indexed.
- **FR-020**: `annotate` MUST write the subjects of each Markdown section to `sections.<path>.skos.subject`, and of each PDF page to `pages.<n>.skos.subject`, of the sidematter, as prefixed names when the scheme declares a prefix for them, else as full IRIs.
- **FR-021**: Matching MUST cover `prefLabel`, `altLabel` and `hiddenLabel`, case-insensitive, on word boundaries, longest label first, without overlap; subjects keep the order of their first match.
- **FR-022**: A label shared by several concepts MUST be reported and MUST NOT be matched.
- **FR-023**: `annotate` MUST NOT write a subject that the front matter sets for the same section, and MUST NOT write page-level subjects.
- **FR-024**: Every `annotate` run that writes MUST refresh the subjects with no model call; an unchanged folder MUST yield unchanged files.
- **FR-025**: `annotate --check` MUST list the pages whose stored subjects differ from the derived ones.
- **FR-026**: Each chunk MUST carry the union of the page-level subjects and of the subjects of its section or PDF page, page-level first, without duplicates.
- **FR-027**: With a scheme set, each chunk MUST carry under the reserved `skos` key: `subject` (IRIs), `labels` (preferred then alternative labels of its subjects), `broader`, `narrower` and `related` (preferred labels one hop away), each a list without duplicates; hidden labels MUST NOT appear; an unknown subject MUST be reported.
- **FR-028**: `$.skos.labels[*]`, `$.skos.broader[*]`, `$.skos.narrower[*]` and `$.skos.related[*]` MUST project as comma-joined values through `prefix.fields` and `suffix.fields`, like any other list of the metadata.
- **FR-029**: The resolved labels MUST be part of the embedded text and the etag, so a scheme edit embeds again only the chunks it changes.
- **FR-030**: Without a scheme, indexing MUST behave as before this feature.
- **FR-031**: With a scheme set, `index` MUST write the tables `concepts` (IRI, preferred label, definition, scheme), `concept_edges` (from IRI, to IRI, kind) and `chunk_subjects` (chunk id, concept IRI), and keep them in step with the chunks.
- **FR-032**: `graph` MUST export the concept tree and the page-to-concept links as Mermaid or as Turtle, from the database.
- **FR-033**: `init-skos --check` and `status` MUST report the findings of the policy check; `--check` MUST exit 1 when there is one.
- **FR-034**: `annotate` and `index` MUST fail on a scheme that does not parse, and warn on the other findings.
- **FR-035**: The Turtle parser MUST sit behind an optional `skos` extra; a command that needs it without the extra MUST name the extra.

### Key Entities

- **Concept scheme**: `skos.ttl`, the concepts with their labels and relations; the source of truth of labels.
- **Policy**: `skos.yaml`, the rules the scheme is checked against.
- **Subject**: a link from a section, a PDF page or a page to a concept, as `skos.subject` in the sidematter or the front matter.
- **Resolved concepts**: the reserved `skos` mapping of a chunk, read by the projection.
- **Graph tables**: `concepts`, `concept_edges`, `chunk_subjects`.

## Success Criteria

### Measurable Outcomes

- **SC-001**: On `fixtures/skos/`, with the hierarchy scenario, the keyword index matches "database" on the chunk about DuckDB extensions, whose text never says "database"; without concepts, it does not.
- **SC-002**: A second `annotate` run on an unchanged folder changes no file and calls no model.
- **SC-003**: Editing one label of the scheme embeds again only the chunks that carry this concept.
- **SC-004**: An adopter goes from no scheme to a projected, indexed scheme in four commands: `init-skos`, `annotate`, `index`, `search`.
- **SC-005**: The gain of the labels and hierarchy scenarios over the baseline is measured with `evaluate-retrieval` on one corpus and reported, whatever its sign.

## Assumptions

- #108 is on the trunk: `prefix.fields`, `suffix.fields`, `bm25`, per-section attributes written by every `annotate` run, and scenario manifests.
- One scheme per knowledge base; several schemes in one file are accepted and treated as one vocabulary.
- English is the default language of labels; the policy may change it.
- Query-time expansion, model-proposed concepts, mappings to external schemes and multilingual projection are out of scope.
