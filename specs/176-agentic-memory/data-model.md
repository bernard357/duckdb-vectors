# Data model: Agentic memory, phase 1

## Settings

| Key of the manifest | Type | Default | Rule |
| --- | --- | --- | --- |
| `memory` | section | absent | Without it, there is no memory |
| `memory.folder` | text | `memory` | Relative to `pages`, under it, and not `pages` itself |
| `memory.write` | true or false | `false` | Allows `write` and `correct` |

## Files of a note

`<pages>/<memory.folder>/<year>/<id>.md`, and `<id>.md.sidematter.yaml` beside it. A person may move both files together inside the folder.

### The note, written once

| Key | Type | Rule | Requirement |
| --- | --- | --- | --- |
| `title` | text | One line, 1 to 100 characters | FR-001 |
| `memory.id` | text | `<yyyymmdd>-<slug>`, then `-2`, `-3` if it is taken. Slug: 60 characters at most, `note` if the title has no usable letter | FR-006 |
| `memory.kind` | text | `episodic`, `semantic` or `procedural` | FR-002 |
| `memory.created` | text | `2026-12-27T14:12:00Z` | FR-004 |
| `memory.observed` | text, optional | Same form, or a date alone | FR-005 |
| `memory.origin` | list, optional | Locators of documents, or `session:<name>` | FR-005 |
| Body | text | 1 to 300 words, 2,400 characters at most | FR-001 |

### Its sidematter, which can be corrected

| Key | Type | Rule | Requirement |
| --- | --- | --- | --- |
| `memory.keywords` | list | 3 to 7, one line each, 60 characters at most, no repetition | FR-003 |
| `memory.tags` | list | 1 to 5, lower case with hyphens, no repetition | FR-003, FR-004 |
| `memory.context` | text | One line, 1 to 300 characters. The number of sentences is advice, not a check | FR-003 |
| `memory.links.<type>` | list of ids | `related`, `supports`, `refines`, `contradicts`, `supersedes`. Each target exists, and is another note | FR-018 |
| `memory.status` | text | `active`, `superseded` or `retired` | FR-017 |
| `memory.revision` | number | 1, then one more at each correction | FR-015 |
| `memory.updated` | text | Same form as `created` | FR-015 |
| `memory.updated_by` | text | `agent` or `person` | FR-015 |

Other keys of the sidematter, such as `assigned`, and the comments of people stay as they are.

If a key is in both files, the note wins, as for every document. An attribute that a person put in the note cannot be corrected by an agent: the correction is refused, with the reason.

## Version

`<revision>-<8 digits>`. The digits are the start of a SHA-256 over the title, the text and the `memory` mapping of both files, written as JSON with sorted keys. It is computed, never written.

## States

| From | To | By |
| --- | --- | --- |
| None | `active` | `write` |
| `active` or `retired` | `superseded` | A link `supersedes` that points to the note, or a correction |
| `active` or `superseded` | `retired` | A correction |
| `superseded` or `retired` | `active` | A correction |

A target of `supersedes` also gets one more revision. When the link is taken away, the status of the target stays: the caller corrects it if needed. A chain of `supersedes` never comes back to its start.

## In the database

| Place | Content |
| --- | --- |
| `chunks` | One row for a note. `text` is the body, `title` the title, `metadata` the merge of both files |
| `chunks.note_tags` | New column, text, empty by default, and always empty without a memory in the manifest. Lines `context`, `keywords` and `tags` of a note |
| `index_state`, fields of the keyword index | `note_tags` is added when the file holds a note |
| `index_state`, projection | New key `note_fields`, beside `fields` |

Schema version: 2, unchanged. An existing database gets the column when it is opened for writing.

## Invalid files

A Markdown file of the memory folder that breaks a rule is not indexed. The report of the run counts it under a new reason, `invalid_note`, and a warning gives the file and every problem. Two files with the same id are both indexed, with a warning, and the id cannot be corrected until a person repairs it.

One exception: a person may write a longer text or fewer keywords by hand. The note is indexed, with a warning, as long as it has an id, a kind, a date, a text and a status. Agents get the strict rules.
