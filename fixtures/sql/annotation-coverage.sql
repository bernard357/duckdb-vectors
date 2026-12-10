-- Share of the chunks that carry each metadata path.
SELECT path,
       count(DISTINCT chunk_id) AS chunks,
       round(100.0 * count(DISTINCT chunk_id) / (SELECT count(*) FROM kb_chunks), 1)
           AS percent,
       count(DISTINCT value) AS distinct_values
FROM kb_annotations
GROUP BY path
ORDER BY chunks DESC, path;
