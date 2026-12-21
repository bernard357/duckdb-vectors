-- Chunks with SKOS subjects but no label: the subjects are not in the scheme.
SELECT chunk_id, locator,
       json_extract(metadata, '$.skos.subject') AS subjects
FROM kb_chunks
WHERE chunk_id IN (SELECT chunk_id FROM kb_subjects)
  AND coalesce(json_array_length(json_extract(metadata, '$.skos.labels')), 0) = 0
ORDER BY locator, chunk_id;
