# Feature Specification: The cycle of managed documentation

**Feature Branch**: `main` (no branch created for features)

**Created**: 2026-12-31

**Status**: Draft

**Input**: GitHub issue [#190](https://github.com/bernard357/duckdb-vectors/issues/190): give people and agents one documented cycle to build and maintain a knowledge base, and add the links that are missing between the existing commands.

**Ticket**: #190 (synced 2026-12-31)

![At the top, a line for quick answers: file, index, question. Below, a loop for knowledge management: from index to evaluate, explore, structure, annotate, and back to index.](../../documentation/media/managed-documentation-cycle.excalidraw.png)

Two needs share one index. For quick answers, a person files documents, indexes them and asks questions. For knowledge management, a person continues with the loop: evaluate, explore, structure, annotate, then index again.

| Stage | What it does | Commands of today | Added here |
| --- | --- | --- | --- |
| 1. File | Add, modify or delete pages; transcode when needed | Native readers, skill `transcode-to-markdown` | Origin of transcoded pages |
| 2. Index | Embed what changed | `index` | Nothing |
| 3. Evaluate | Write questions, measure, find the gaps | `generate-questions`, `import-questions`, `evaluate-retrieval`, `evaluate-campaign` | List of gaps |
| 4. Explore | See what the corpus contains | `explore` | Profile of the corpus |
| 5. Structure | Define topics and concepts | `assess-topics`, `assess-skos`, `update_vocabulary` | Clusters as evidence |
| 6. Annotate | Give labels and contexts to pages and sections | `annotate`, `assign_labels` | Labels from the command line |

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Get quick answers, and stop there (Priority: P1)

A person has a bunch of files and wants answers. They index the folder, ask a question, and are not pushed into knowledge management. When the files change later, `dv status` tells them to index again.

**Why this priority**: it is what most people want, and all the other stages start from this index. Today, `dv status` says nothing when a page is modified or deleted, so answers become wrong in silence.

**Independent Test**: index a folder, then modify, add and delete files, and read `dv status` after each change.

**Acceptance Scenarios**:

1. **Given** a folder that was just indexed, **When** the person runs `dv status`, **Then** it says that search is ready, and shows the other stages as optional.
2. **Given** an indexed folder, **When** a page is modified, added or deleted, **Then** `dv status` names this page and suggests `duckdb-vectors index`.
3. **Given** a new file in any format that `index` reads, such as Word or Excel, **When** the person runs `dv status`, **Then** the file is reported as not indexed.

---

### User Story 2 - Know where the knowledge base stands (Priority: P1)

A person or an agent who comes back to a knowledge base runs one command, and learns the state of each stage and the next command to run.

**Why this priority**: it is the link between the stages. Without it, a person has to know a dozen commands and their order.

**Independent Test**: bring a small corpus through the six stages, and compare the answer of `dv status` with the expected one after each stage.

**Acceptance Scenarios**:

1. **Given** any state of a knowledge base, **When** the person runs `dv status`, **Then** each of the six stages has a state, a reason and a command, and one next command is suggested.
2. **Given** labels that were written after the last indexing, **When** the person runs `dv status`, **Then** it suggests to index again.
3. **Given** a knowledge base with no question, **When** the person runs `dv status`, **Then** it suggests to import or generate questions, says which one calls a paid model, and still gives the command of the stage "explore".
4. **Given** the last evaluation is older than the last indexing that changed something, **When** the person runs `dv status`, **Then** it suggests to evaluate again.

---

### User Story 3 - See what is missing (Priority: P2)

After an evaluation, a person reads a list of gaps, and each one says which stage repairs it.

**Why this priority**: scores say that something is wrong, not what to do. The gaps give a reason to the next turn of the loop.

**Independent Test**: run the command on a corpus made with one defect of each kind, and compare the list with the known defects.

**Acceptance Scenarios**:

1. **Given** the corpus with known defects, **When** the person asks for the gaps, **Then** every known defect is listed once, with its evidence and the stage that repairs it, and nothing else is.
2. **Given** a knowledge base with no cluster and no vocabulary, **When** the person asks for the gaps, **Then** only the kinds that apply are listed, and the others are named as not checked.
3. **Given** a test question that fails, **When** the person asks for the gaps, **Then** it is counted, and neither its text nor its pages are shown.

---

### User Story 4 - Turn clusters into approved labels (Priority: P2)

A person explores the corpus, sees which subjects the vocabulary misses, chooses names, and gives them to the right sections, from the command line or through an agent. They can also delegate this work to the agent, and read its report.

**Why this priority**: it is the heart of knowledge management. Today the clusters do not feed the vocabulary, and labels cannot be given from the command line.

**Independent Test**: on an indexed corpus, read a proposal with its clusters, approve one label, assign it from the command line, index, and filter on it.

**Acceptance Scenarios**:

1. **Given** current clusters, **When** the person asks for a proposal of topics or concepts, **Then** each proposed name shows the clusters that it covers, and the clusters that no name covers are listed.
2. **Given** an approved label and a cluster, **When** the person assigns it from the command line with a dry run, **Then** they see the sections that would change, and nothing is written.
3. **Given** a request that delegates the work, such as "organise this knowledge base, and do not wait for me", **When** the agent runs the loop, **Then** it writes labels and vocabulary without asking, and reports what it wrote.
4. **Given** a request that does not delegate, **When** the agent has its proposals, **Then** it shows them once, together, and waits for one answer.

---

### User Story 5 - Know the shape of a corpus before working on it (Priority: P3)

A person who receives a folder sees its formats, its sizes, its copies and the pages with no heading, with the clusters.

**Why this priority**: these defects harm the search, but a person can find them by hand.

**Independent Test**: explore the corpus with known defects, and compare the profile with the list of defects.

**Acceptance Scenarios**:

1. **Given** a Word file beside its transcoded page, **When** the person explores the corpus, **Then** the pair is reported as a copy.
2. **Given** a page with no heading, **When** the person explores the corpus, **Then** this page is named.

---

### User Story 6 - Transcode again when a source changes (Priority: P3)

A person keeps the originals outside of the folder of pages. Each transcoded page says where it comes from, so that only the originals that changed are transcoded again.

**Why this priority**: it matters only for corpora with files that native reading serves badly.

**Independent Test**: transcode two files, change one, run the skill again, and look at which page changed.

**Acceptance Scenarios**:

1. **Given** two transcoded files, **When** one original changes and the skill runs again, **Then** only its page is written.
2. **Given** a transcoded page that a person corrected by hand, **When** its original changes, **Then** the skill leaves the page as it is, and reports it.

### Edge Cases

- An empty folder: the stage "file" is the current one, and no command is suggested that would fail.
- A file that `index` leaves out by rule, or cannot read: it is not reported as modified at each run. An unreadable file is a gap, with its reason.
- A renamed page: reported as one page added and one deleted.
- A page modified, then put back as it was: not reported as modified.
- A knowledge base without a manifest: `dv status` compares the folder that was indexed last. When this folder is not there, it says that it cannot compare, instead of saying that all is well.
- An index made by an earlier release: if it does not hold what the comparison needs, `dv status` says so, and suggests to index.
- Clusters that are outdated: they are not used as evidence, and the stage "explore" is to do again.
- Evaluation of the test questions only: the gaps say that the development questions were not evaluated, and how to do it.
- An original deleted after transcoding: the skill reports its page, and does not delete it.

## Requirements *(mandatory)*

### Functional Requirements

**Status and guidance**

- **FR-001**: `dv status` MUST give, for each of the six stages in the order of the cycle, a state (`done`, `to do`, `to do again` or `not checked`), a reason and a command.
- **FR-002**: `dv status` MUST report the documents that were added, modified or deleted since the last indexing, for all the formats that `index` reads, and with the same rules for ignored files.
- **FR-003**: `dv status` MUST report the documents whose labels, contexts or other sidematter changed since the last indexing.
- **FR-004**: `dv status` MUST suggest one next command: the first stage, in the order of the cycle, that is to do or to do again. Unfinished batch jobs keep their priority.
- **FR-005**: After an indexing, `dv status` MUST say that search is ready, and mark the stages from "evaluate" to "annotate" as optional.
- **FR-006**: `dv status` MUST find the questions wherever `evaluate-retrieval` finds them. An evaluation that is older than the last indexing that changed something, or than the last change of the questions, MUST be to do again.
- **FR-007**: A suggested command that can call a paid model MUST be marked as such, with a free alternative when there is one.
- **FR-008**: `dv status` MUST write nothing, and call no model.

**File**

- **FR-009**: The skill `transcode-to-markdown` MUST write in each page the path of its original and a fingerprint of its content. This origin MUST NOT be embedded with the text by default.
- **FR-010**: Run again, the skill MUST transcode only the originals that are new or changed. It MUST NOT replace a page corrected by hand, and MUST report these pages and those whose original is gone.
- **FR-011**: The skill MUST keep the originals outside of the folder of pages, and leave to native reading the files that it serves well.

**Evaluate**

- **FR-012**: A command MUST list the gaps of a knowledge base, computed from the files, the index, the vocabulary and the last evaluation, with no call to a model. The same knowledge base MUST give the same list, in the same order.
- **FR-013**: The gaps MUST be of the kinds below, each with its evidence and the stage that repairs it.
- **FR-014**: The gaps MUST name the development questions only. For the test questions, they MUST give a count, without text, answer or page.
- **FR-015**: A kind of gap whose input is missing or outdated MUST be named as not checked, with the command that provides this input.

| Kind of gap | Condition | Repaired in |
| --- | --- | --- |
| Question without answer | No relevant passage in the first 20 results of the hybrid search | Evaluate, when the question or its quote is wrong; else file, structure or annotate |
| Cluster without label | No chunk of the cluster has a topic or a concept of the vocabulary | Structure |
| Unused label | No document has this topic or concept, or a narrower concept | Structure or annotate |
| Page without label | The vocabulary exists, and neither the page nor its sections have a topic or a concept | Annotate |
| Page not indexed | The page is new, modified or unreadable | File or index |
| Stale annotation | The page changed after its annotation | Annotate |

**Explore**

- **FR-016**: Exploration MUST give the profile of the corpus: number and size of the documents by format, copies, and pages with no heading. Two documents are copies when they have the same text, or when one is the transcoded page of the other.
- **FR-017**: The profile MUST be the same on the CLI, MCP and Python. The clusters of [#189](../189-explore-corpus/spec.md) MUST NOT change.

**Structure**

- **FR-018**: With current clusters, `assess-topics` and `assess-skos` MUST show for each candidate the clusters that it covers, and list the clusters that no candidate covers, with their distinctive terms.
- **FR-019**: Without current clusters, both commands MUST give the same proposals as today, and say that clusters would help.
- **FR-020**: Both commands MUST keep their rules on files: they write a proposal only where no vocabulary exists, never replace a curated file without `--force`, and `--dry-run` writes nothing. The clusters are shown in the report, not in the file.

**Annotate**

- **FR-021**: A command MUST assign and remove labels of the vocabulary, with the same arguments, defaults, answers and refusals as `assign_labels` on MCP and Python, including the dry run.
- **FR-022**: The skill and the prompt MUST advise the agent to write with the arguments of its preview, and to preview again when it changes the share or the exclusions. The tool MUST NOT refuse a write that has no preview.
- **FR-023**: A person MUST be able to delegate the approvals in their request. The agent then writes without waiting, and reports the vocabulary added, the labels with their number of sections, and how to undo them. Without delegation, the agent MUST ask once per turn of the loop, for all its proposals together. The setting `mcp.write` still allows or forbids any write. Delegation does not cover the commands that call a paid model, unless the request says so: the agent skips them and reports it.

**One cycle for all**

- **FR-024**: The page on building a knowledge base MUST present the quick path first, then the loop, with the diagram of the cycle, and the CLI, MCP and Python side by side. The pages and references named in the ticket MUST use the same stages, names and order.
- **FR-025**: The skills `duckdb-vectors`, `annotate-duckdb-vectors` and `evaluate-duckdb-vectors`, and the prompt `organise_knowledge_base`, MUST lead an agent through the stages in this order, with the questions written before the vocabulary, and the approvals of FR-023.
- **FR-026**: No existing command may be removed or renamed.

### Key Entities

- **Stage**: one of the six steps of the cycle, with its state, its reason and its command. It is computed at each call, never stored.
- **Gap**: a kind, a subject (question, cluster, label or page), its evidence and the stage that repairs it. It is computed, never stored, and carries no decision of a person.
- **Profile**: the formats, sizes, copies and pages with no heading of a corpus.
- **Origin**: the path and the fingerprint of the original, written in a transcoded page.

### Changed requirements

- In [189-explore-corpus](../189-explore-corpus/spec.md): FR-013 stands for the list of drafts. The suggestion of `dv explore` now follows the order of the cycle, so "evaluate" comes first.
- In [170-knowledge-loop](../170-knowledge-loop/spec.md): FR-026 stands by default, and FR-023 above adds that a person can delegate the approval.

## Success Criteria *(mandatory)*

- **SC-001**: A person who has a folder of files gets a first answer after two commands, and no message asks for more.
- **SC-002**: On the corpus with known defects, 100% of the modified, added and deleted files are reported by `dv status`, in all the formats that are indexed, with no false report on an unchanged folder.
- **SC-003**: On the same corpus, the list of gaps has every known defect, and no other.
- **SC-004**: Starting from new files, a person who follows only the suggested commands completes one turn of the loop, without reading the documentation.
- **SC-005**: In 5 recorded runs out of 5 where the person delegates, the agent completes the loop without a question, and its report names every label that it wrote.
- **SC-006**: On a real corpus, a second turn that starts from the gaps of the first one closes at least half of them, and the evaluation of both turns is written in the ticket, better or not.
- **SC-007**: `dv status` answers in less than 5 seconds on a folder of 5,000 documents, on a laptop.

## Order of delivery

Each step is useful alone, and lands with its tests and its reference pages.

1. The corpus with known defects, then `dv status` (FR-001 to FR-008).
2. The gaps (FR-012 to FR-015).
3. Labels from the command line, and delegation to the agent (FR-021 to FR-023).
4. Clusters as evidence for the vocabulary (FR-018 to FR-020).
5. The profile of the corpus (FR-016 and FR-017).
6. The origin of transcoded pages (FR-009 to FR-011).
7. The procedures, the skills, the prompt and the journey of an agent (FR-024 to FR-026), then two turns on a real corpus.

No stage needs a ticket of its own for now.

## Out of Scope

- A backlog of decisions for the next turn, and any storage of gaps.
- One command that runs the whole cycle, a workflow engine, or a scheduler.
- Collecting from remote sources (SharePoint, Confluence, S3), and OCR.
- The TypeScript SDK, and other clustering algorithms.
- Gaps and evaluation on MCP and Python.

## Assumptions

- On 2026-12-31, on a scratch corpus, `dv status` did not report a modified page, a deleted page, a new Word file, or a file `.questions-and-answers.yaml`. FR-002, FR-003 and FR-006 come from there.
- With the same arguments, the preview and the write of `assign_labels` already select the same sections. In the recorded journey, the agent previewed 2 pages with the default share, then wrote 6 with `share: 1`. These 6 pages were the whole group that the person had approved. So FR-022 advises, and does not enforce.
- The evaluation compares fields that are embedded with the text, such as topics in a prefix. It does not measure filters, so "validated tagged retrieval" means the first kind only.
- Labels go to sidematter files, under version control in most cases, so a person can review and undo the work of an agent after the fact.
- The new commands are named `dv gaps` and `dv assign-labels`, the second one after the MCP tool. The plan can propose better names.
- The stages were run by hand on 2026-12-31, on English and French corpora. The [research](research.md) has what each stage gave, and FR-020 was corrected after it.
