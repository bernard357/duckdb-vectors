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

### Results of 2026-12-23

The end-to-end steps pass in a real session over stdio. The sizes are those of the corpus of the spike:

| Criterion | Target | Measured |
| --- | --- | --- |
| SC-002, `describe_database` | 1,000 tokens | 528, and 656 for 10,000 documents |
| SC-003, `count_documents` | 50 tokens | 9 |
| SC-004, `list_chunks` on the document of 21 chunks | 5,544 tokens | 4,981 |
| SC-007, definitions of the eleven tools | 3,000 tokens | 2,931 |

SC-004 depends on the length of the text. On the ten documents of 21 chunks, `list_chunks` costs 33 to 59% of the former `find`, and more than half on two of them, whose text is the longest.

Median times on a synthetic database of 10,000 documents, 200,000 chunks and 2.8 million attribute rows, with the `hashing` backend. The goal is one second:

| Tool | Time |
| --- | --- |
| `count_documents`, two attributes | 39 ms |
| `describe_documents`, 20 documents | 56 ms |
| `describe_database` | 61 ms |
| `list_concepts`, 200 concepts | 63 ms |
| `list_documents` | 67 to 112 ms |
| `list_chunks` | 78 to 95 ms |
| `describe_attributes`, all names | 88 ms |
| `list_values` | 91 ms |
| `describe_attributes`, ten names and a filter | 852 ms |

## With an agent

Before the release, by hand, with the same model on both surfaces:

1. **SC-001**: connect two knowledge bases, ask ten questions, five for each. Count the calls to the wrong one.
2. **SC-008**: run the tasks of the spike that this increment covers, on the last release and on the new surface: judge the scope, list and count by topic, find documents without owner, read a whole document, compare two folders, browse the concepts. Record the success, the number of calls and the tokens.

Results of 2026-12-23: SC-008 is met, with the same success and 34% fewer tokens. SC-001 is missed on one question out of ten. See the [comparison](agent-comparison.md#results).
