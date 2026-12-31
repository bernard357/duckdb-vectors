# A corpus with known defects

It checks the cycle of managed documentation (issue #190). Each defect is there on purpose, so do not correct it.

| File | Defect |
| --- | --- |
| `pages/travel.docx` and `pages/travel.md` | An original beside its transcoded page |
| `pages/no-heading.md` | A page with no heading |
| `pages/engine.md` | A subject that no topic of the vocabulary names |
| `pages/rooms.md` | None: it gives more than 20 passages, so that a search can miss one. No topic names it |
| `pages/.topics.yaml` | The topic Visitors, which no page has |
| `pages/.questions-and-answers.yaml` | The question `canteen-hours`, whose words are those of the meeting rooms: the page that answers is not in the first 20 results |

The question `secret-test` is kept for the test: no list of gaps may show it.
