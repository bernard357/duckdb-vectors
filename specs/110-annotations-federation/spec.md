# Feature Specification: Retrieval annotations federation

**Feature Branch**: `110-annotations-federation`

**Created**: 2026-12-08

**Status**: Implemented, retrofitted from the code

**Sources**: #110; builds on #108 (section attributes, scenario manifests) and #109 (SKOS concepts); `documentation/tags-reference.md`; the results workbooks

## User Scenarios & Testing

### User Story 1 - A collection proposes its own vocabulary (Priority: P1)

The knowledge manager wants concepts or topics, but has no vocabulary, and one written from memory either matches nothing or reflects what its author believes the pages say. `assess-topics` and `assess-skos` read the pages and propose a bounded vocabulary, with no model, and report the pages that match nothing. The proposal goes to dot files at the root of the pages, `.topics.yaml`, or `.skos.ttl` with its policy `.skos.yaml`, for a person to review. A curated file is never replaced by accident, and `--check` validates the vocabulary in use.

**Why this priority**: SKOS and topics cannot start without a vocabulary.

**Independent Test**: Run `assess-topics` and `assess-skos` on `fixtures/assessment/`, and compare with the expected proposals.

**Acceptance Scenarios**:

1. **Given** the three pages of `fixtures/assessment/`, **When** `assess-topics` runs twice, **Then** both runs write the same `.topics.yaml`, equal to `expected.topics.yaml`, with no model call [FR-036].
2. **Given** a folder of pages, **When** `assess-topics --max-topics 2` runs, **Then** the proposal holds at most 2 topics; a bound outside 1 to 50 is refused [FR-037].
3. **Given** a curated `.topics.yaml`, **When** `assess-topics` runs without `--force`, **Then** the file is unchanged; with `--dry-run` nothing is written [FR-038].
4. **Given** a vocabulary with a duplicate label, **When** `assess-topics --check` runs, **Then** it reports the finding and exits with status 1; a clean vocabulary exits with status 0 [FR-039].
5. **Given** a folder with `.topics.yaml`, `.skos.ttl` and `.skos.yaml`, **When** it is indexed, **Then** no chunk comes from them, and no page list holds them [FR-040].

---

### User Story 2 - Sections carry the topics of the collection (Priority: P1)

`annotate` matches the labels and aliases of `.topics.yaml` in every section, its headings included, and writes the labels it finds to the sidematter. A page that names its own `topics` in the front matter keeps them. The chunkers put the topics of the page and of its section on every chunk, and a projection reads them like any other list.

**Why this priority**: It is the method that the assess phase prepares.

**Independent Test**: Annotate `fixtures/topics/pages/` and compare the projected text with `fixtures/topics/expected.txt`.

**Acceptance Scenarios**:

1. **Given** a topic "Returns" with the alias "return", **When** a section says "a return", **Then** its sidematter entry holds the label "Returns", not the id [FR-041].
2. **Given** a page whose front matter sets `topics`, **When** `annotate` runs, **Then** its sidematter holds no topic, and its chunks carry the topics of the front matter [FR-042].
3. **Given** `prefix.fields: ["topics: $.topics[*]"]`, **When** the chunks of `fixtures/topics/pages/` are projected, **Then** the text equals `expected.txt` [FR-043].
4. **Given** an annotated folder, **When** a label of the vocabulary changes, **Then** `annotate --check` lists the pages whose topics are stale [FR-044].

---

### User Story 3 - Free annotations need no model (Priority: P1)

Breadcrumbs, notes, concept subjects and topics are derived from the pages. A knowledge manager with no model, or who does not want to pay for section contexts, still writes them with `annotate`.

**Why this priority**: The free methods are the first step of the ladder; they must not wait for a provider.

**Independent Test**: Run `annotate` on a copy of `fixtures/tagged/` whose manifest sets no model.

**Acceptance Scenarios**:

1. **Given** a manifest with no `annotation.model`, **When** `annotate` runs, **Then** the breadcrumbs and topics are written, no context is, and the output says the contexts were skipped [FR-045].
2. **Given** a manifest with a model, **When** `annotate --no-context` runs, **Then** no context is written; `--no-context` with `--model` or `--from-pack` is refused [FR-046].
3. **Given** a folder annotated without contexts, **When** `annotate --check` runs with no model, **Then** it exits with status 0; with a model configured, it reports the missing `crc` [FR-047].

---

### User Story 4 - Verified questions travel with the corpus (Priority: P1)

The judged and split questions of a work folder become a reference set: one YAML file, under a licence, with a digest, that a third party replays. The set is the end of the manual work: an unrated question, or a valid one with no golden passage, is refused.

**Why this priority**: Every measurement of this feature is scored on a reference set.

**Independent Test**: Import `fixtures/evaluation/tagged/reference-set.yaml`, export it again, and compare the digests.

**Acceptance Scenarios**:

1. **Given** a judged and split work folder, **When** `export-reference-set --licence CC-BY-4.0` runs, **Then** the file holds every question with its split and evidence, and its digest; an unsplit work folder is refused [FR-048].
2. **Given** a reference set, **When** `import-reference-set` runs, **Then** `validation.json` keeps its split; an existing `validation.json` is not replaced without `--force` [FR-049].
3. **Given** two files with the same questions in another order and other provenance, **When** their digests are computed, **Then** they are equal; a changed grade changes the digest [FR-050].
4. **Given** a set with an unrated question, a valid question without golden evidence, a duplicate id, an unknown stratum, a split other than dev or test, or no licence, **When** it is loaded, **Then** it is refused with the question named [FR-051].

---

### User Story 5 - A campaign measures every projection at once (Priority: P1)

The knowledge manager scores a folder of scenario manifests against one baseline on one reference set, in one run, with one correction for the number of tests, and keeps the provenance a reader needs to replay it.

**Why this priority**: It turns a set of projections into a decision.

**Independent Test**: Run `evaluate-campaign` on a copy of `fixtures/tagged/` with three scenarios of `fixtures/scenarios/`.

**Acceptance Scenarios**:

1. **Given** three scenarios, **When** `evaluate-campaign` runs, **Then** each is scored against the same baseline, and `campaign.json` holds 3 tests corrected with Holm [FR-052].
2. **Given** a scenario that sets `embeddings` to another model than the baseline, **When** `evaluate-campaign` runs, **Then** it is refused before anything is indexed, and the message names the key [FR-053].
3. **Given** a campaign, **When** it ends, **Then** each scenario has a result file that `compare-results` reads, and `campaign.json` records the reference-set digest, the manifest digests, the vocabulary digests and the git state [FR-054].
4. **Given** a scenario with no effect, **When** the summary is printed, **Then** it is listed like the others [FR-055].

---

### User Story 6 - One page says which annotation to try (Priority: P2)

A knowledge manager whose search returns the wrong passage reads one hub that maps the symptom to a method, with its cost and its evidence, and one page per method that says, plainly, when its gain has not been measured.

**Why this priority**: It serves adoption; the commands work without it.

**Independent Test**: Read the sidebar and the method pages of `documentation/`.

**Acceptance Scenarios**:

1. **Given** the documentation, **When** the sidebar is read, **Then** the group "Prepare retrieval annotations" lists the hub first, the five method pages, and the evaluation page last [FR-056].
2. **Given** the pages of SKOS concepts, topics and notes, **When** they are read, **Then** each says "not measured" for the gain it has no campaign for [FR-057].

---

### User Story 7 - Agents annotate and evaluate with skills (Priority: P2)

An agent asked to annotate a folder or to measure a projection follows a skill, and runs its scripts instead of inventing commands.

**Why this priority**: It extends the reach of the feature to agents.

**Independent Test**: Run each script of `skills/annotate-duckdb-vectors/scripts/` and `skills/evaluate-duckdb-vectors/scripts/` on the fixtures.

**Acceptance Scenarios**:

1. **Given** the two skills, **When** their scripts are read, **Then** they import only the standard library, PyYAML and the package [FR-058].
2. **Given** a curated `.topics.yaml`, **When** `assess_collection.py` writes into the pages folder, **Then** the file is unchanged; `write_scenarios.py` refuses an existing scenario without `--force` [FR-059].
3. **Given** a campaign folder, **When** `summarize_campaign.py` runs, **Then** it prints every scenario and the reference-set digest [FR-060].

---

### User Story 8 - A benchmark repeats the campaign over a matrix (Priority: P3)

A maintainer measures every method, before and after the text, with and without the keyword index, for several embedders, with the same functions as the command.

**Why this priority**: It serves the public campaigns, not the adopter.

**Independent Test**: Run `scripts/benchmark_annotations.py` on a copy of `fixtures/tagged/` with two models.

**Acceptance Scenarios**:

1. **Given** two models, **When** the benchmark runs, **Then** it writes one campaign per model and prints one table; `--dry-run` writes nothing [FR-061].

### Edge Cases

- A folder of three pages or fewer keeps candidates found on one page only, since none can be found on two.
- A heading that opens more than 15% of the pages is furniture, unless the front matter or a title carries it.
- A section whose text names no topic gets none, and projects nothing for it.
- A reference set whose evidence names a page missing from the folder scores that question as a miss; the skill script reports it before the campaign.
- A scenario name equal to `baseline` or `scenario`, or a duplicate name, is refused.

## Requirements

### Functional Requirements

- **FR-036**: `assess-topics` and `assess-skos` MUST propose a vocabulary from the front matter, titles, headings, bold terms and link texts of the pages, with no model call, and give the same proposal on every run.
- **FR-037**: The proposal MUST be bounded: `--max-topics`, 20 by default, from 1 to 50, and `--check` MUST accept a curated list of up to 50 topics; a SKOS proposal at 20 concepts and a depth of three.
- **FR-038**: An existing vocabulary file MUST NOT be replaced without `--force`; `--dry-run` MUST write nothing.
- **FR-039**: `--check` MUST validate the vocabulary in use and exit with status 1 on a finding.
- **FR-040**: `.topics.yaml`, `.skos.ttl` and `.skos.yaml` MUST be read from the root of the pages, and MUST never be indexed or listed as pages.
- **FR-041**: `annotate` MUST write to `topics` the labels, not the ids, of the topics whose label or alias a section or its headings name, whole word, case ignored.
- **FR-042**: A page whose front matter sets `topics` MUST keep them, and `annotate` MUST write no topic for it.
- **FR-043**: Every chunk MUST carry the topics of its page and of its section under the reserved `topics` key, so `$.topics[*]` projects them.
- **FR-044**: `annotate --check` MUST list the pages whose stored topics differ from those the vocabulary gives now.
- **FR-045**: Without `annotation.model`, `annotate` MUST write the breadcrumbs, notes, concept subjects and topics, write no context, call no model, and say that the contexts were skipped.
- **FR-046**: `annotate --no-context` MUST skip the contexts when a model is set, and MUST refuse `--model` and `--from-pack`.
- **FR-047**: `annotate --check` MUST expect a current `crc` only when contexts are in use.
- **FR-048**: `export-reference-set` MUST write the judged and split questions of the work folder as one YAML file with a licence and a digest, and MUST refuse an unsplit work folder.
- **FR-049**: `import-reference-set` MUST make the set the questions of the work folder with its frozen split, and MUST NOT replace existing questions without `--force`.
- **FR-050**: The digest MUST cover the corpus, the strata, the split rule and the questions, in a stable order, and MUST NOT depend on the licence, the provenance or the order of the questions.
- **FR-051**: A reference set MUST be refused when a question is unrated, a valid question has no golden evidence, an id is repeated, a stratum is undeclared, a split is not dev or test, or the licence is missing.
- **FR-052**: `evaluate-campaign` MUST score every scenario of a folder against one baseline on one reference set, and MUST apply one Holm correction across them.
- **FR-053**: A scenario that sets `pages`, `work`, `embeddings`, `chunking` or `annotation` to another value than the baseline MUST be refused before anything is indexed, with the key and both values.
- **FR-054**: A campaign MUST write one result file per scenario, readable by `compare-results`, and `campaign.json` with the reference-set digest, the manifest digests, the vocabulary digests, the git state, the model, the chunker, the p-values before and after correction and the gains per stratum.
- **FR-055**: The summary of a campaign MUST list every scenario, whatever the sign or the significance of its gain.
- **FR-056**: The documentation MUST hold a hub, one page per annotation method and an evaluation page, in one sidebar group.
- **FR-057**: A method page MUST state its measured gain with its source, or say "not measured".
- **FR-058**: The scripts of the two skills MUST use only the standard library, PyYAML and the package.
- **FR-059**: The scripts MUST NOT replace a curated vocabulary or an existing scenario without an explicit option.
- **FR-060**: `summarize_campaign.py` MUST print every scenario of a campaign and its provenance.
- **FR-061**: `scripts/benchmark_annotations.py` MUST run one campaign per embedding model over a matrix of methods, placements and keyword index, with the functions of the command, and MUST write nothing with `--dry-run`.

### Key Entities

- **Topic list**: `.topics.yaml`, the bounded, reviewed themes of a collection: id, label, aliases, description.
- **Proposal**: the candidates of an assess pass, with the pages each one covers and the pages that match none.
- **Reference set**: the portable, rated questions of a corpus, with their evidence, strata, split, licence and digest.
- **Scenario**: a manifest that sets only a projection.
- **Campaign**: the scores of every scenario of a folder against one baseline, with one correction and its provenance.

## Success Criteria

### Measurable Outcomes

- **SC-001**: A knowledge manager goes from a folder with no vocabulary to projected topics in four commands: `assess-topics`, `annotate`, `index`, `search`.
- **SC-002**: A third party who holds the pages and the reference set reproduces a campaign's scores, and checks it by the digests.
- **SC-003**: No method page claims a gain that a results workbook does not hold.
- **SC-004**: A campaign of nine scenarios indexes the baseline once.

## Assumptions

- #108 and #109 are on the trunk: `prefix.fields`, `suffix.fields`, scenario manifests, `skos.subject` and the `skos` extra.
- #109 was closed before the rename to `.skos.ttl`, `.skos.yaml` and `assess-skos`, with two todos left open: a concept scheme for one corpus of the results workbooks, reviewed by a person who knows the domain, and its measurement with `skos-labels.yaml` and `skos-hierarchy.yaml`. #110 carries both, under the names of this spec, in its measurement of the unmeasured methods. Nothing is posted on #109.
- The public-corpus campaigns that would measure topics, SKOS and the projected notes are run separately; until they are, the method pages say "not measured".
- One vocabulary of each kind per collection.
