-- Chunks with no topic, once the collection uses topics at all.
SELECT chunk_id, locator, section_path
FROM kb_chunks
WHERE EXISTS (SELECT 1 FROM kb_topics)
  AND chunk_id NOT IN (SELECT chunk_id FROM kb_topics)
  AND words > 0
ORDER BY locator, chunk_id;
