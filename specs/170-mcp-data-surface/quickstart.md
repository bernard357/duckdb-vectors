# Quickstart: validate the MCP data surface

The shapes are in the [contract](contracts/mcp-tools.md), the reasons in the [research](research.md).

## Gate

```bash
make lint
make test
make build-documentation
```

## End to end

Prepare a folder outside the repository, with a manifest that has a `title`, a `description` and a SKOS scheme of three levels, and these documents:

| Document | Content |
| --- | --- |
| `a.md` | one section about topic x, another about topic y |
| `b.md` | one section about x, another without topic |
| `c.md` | no topic |
| `d.md` | a subject at the lowest level of the scheme |

Index it with the `hashing` backend, connect an MCP client, then check:

1. The instructions of the server hold the title and the description.
2. `count_documents` with `{"topics": {"all": ["x", "y"]}}` gives 1.
3. `list_documents` with `{"topics": {"exists": false}}` gives `c.md` and `d.md`, not `b.md`.
4. `list_documents`, `list_chunks` and `list_values` with `limit: 1`, followed to the end, give each item once and the same `total`.
5. `list_concepts`, then a filter `under` each id: `documents_under` equals the total of `list_documents`.
6. `search` without `attributes` gives no metadata. With them, the order of the hits is the same.
7. Change `c.md`, call `index`, wait for `idle`: the filter on `indexed_at` from `started_at` gives `c.md` only. A cursor of step 4 is refused.
8. The tool list has 13 names, without any removed one.

## Sizes

On a corpus of about 200 documents, compare with the targets of SC-002, SC-003 and SC-004. A test checks SC-007 on the tool definitions.

## With an agent

Before the release, by hand, with the same model on both surfaces:

1. **SC-001**: connect two knowledge bases, ask ten questions, five for each. Count the calls to the wrong one.
2. **SC-008**: run the tasks of the spike that this increment covers, on the last release and on the new surface: judge the scope, list and count by topic, find documents without owner, read a whole document, compare two folders, browse the concepts. Record the success, the number of calls and the tokens.
