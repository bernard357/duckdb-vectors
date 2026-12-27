# Data model: Agentic memory, phase 2

Notes, versions and links do not change: see [phase 1](../176-agentic-memory/data-model.md). This phase adds one attribute to the files, and the models of the answers. The database has no new table or column.

## In the sidematter file

| Key | Form | Rule |
| --- | --- | --- |
| `memory.sources` | List of `<8 hex> <locator>` | Written by the memory, for each document of `memory.origin` that is a file under the pages. Renewed by each correction. Not embedded, and part of the version |

```yaml
memory:
  sources:
    - 3fa94c01 file://faq/billing.md
```

The hash is the start of the SHA-256 of the file, with the line ends of Unix, so that Windows and Linux agree.

## Correction

One item of `Memory.correct_many`.

| Field | Form | Rule |
| --- | --- | --- |
| `Correction.id` | Text | An existing note, once in a call |
| `Correction.version` | Text | The version that was read |
| `Correction.keywords`, `tags`, `context` | As in a note | Empty: no change. Same limits as in phase 1 |
| `Correction.status` | `active`, `superseded`, `retired` | Absent: no change |
| `Correction.link` | Ids by type of link | Added to the links of the note. Same checks as in phase 1 |
| `Correction.unlink` | List of ids | Removed from every type. An id that is not linked is refused |

With an id and a version alone, the note is confirmed: its `sources` are renewed. If they are the same, nothing is written.

## CloseNote

| Field | Content |
| --- | --- |
| `CloseNote.id`, `title`, `context`, `status`, `version` | From the note |
| `CloseNote.similarity` | Between 0 and 1, to compare the close notes of one answer only |
| `CloseNote.probable_duplicate` | The rule of [research 1](research.md#1-which-notes-probably-say-the-same-thing), for active notes only |

At most 5 for each new note, the closest first. The notes of the same call are included. A note that the new one supersedes is left out.

## ReviewItem

| Field | Content |
| --- | --- |
| `ReviewItem.check` | One of the checks below |
| `ReviewItem.reason` | One sentence that says what is wrong |
| `ReviewItem.notes` | `id`, `title` and `version` of the notes concerned |
| `ReviewItem.values` | Tags, missing ids, documents or files, when there are some |

| Check | Finds | Usual repair |
| --- | --- | --- |
| `duplicates` | Probable duplicates among active notes, the most similar first | Retire one, or write a note that supersedes both |
| `tags` | Close tags of active notes, with the number of notes of each | Correct the less used one |
| `links` | Links to an id that no note has | `unlink` |
| `contradictions` | Links `contradicts` or `supersedes` between two active notes | Retire one, or supersede both |
| `sources` | Active notes with a document that changed or disappeared | Confirm, or supersede |
| `files` | Files that are not notes, and ids in two files | A person corrects the file |

The review reads the files for `links`, `sources` and `files`, and the index for the others.
