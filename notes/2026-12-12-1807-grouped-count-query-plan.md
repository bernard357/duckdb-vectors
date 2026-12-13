# Grouped count query plan (issue #132)

Date: 2026-12-12. Measured with `EXPLAIN ANALYZE` on an in-memory index of
`fixtures/typed-metadata/pages` (3 pages, 5 chunks, 8 `chunk_attributes` rows),
before adding the grouped cursor.

The query is the grouped branch of `count` in `src/duckdb_vectors/mcp_server.py`:

```sql
WITH matching AS (SELECT chunk_id FROM chunks)
SELECT a.value, count(DISTINCT a.chunk_id) AS n
FROM chunk_attributes AS a JOIN matching AS m ON a.chunk_id = m.chunk_id
WHERE a.path = '$.topics[*]'
GROUP BY a.value ORDER BY n DESC, a.value LIMIT 21
```

The plan reads `chunk_attributes` with a sequential scan (8 rows, one row group)
and `chunks` with a sequential scan (5 rows), then a hash join and hash group-by.
No index scan appears because the table is tiny. The index on `(path, value)`,
`idx_attributes_path_value`, already exists in `src/duckdb_vectors/store.py`,
so no new index was added. The plan was repeated on the 50-topic `fixtures/paged-groups/pages` corpus
(50 attribute rows): `chunk_attributes` is still a sequential scan, one row
group, with the `path = '$.topics[*]'` filter. DuckDB prefers a scan at this
size despite the index. There is no evidence of a per-page full scan at these
volumes, and no index was added; the larger benchmark in issue #131 is the
place to judge bigger corpora.
