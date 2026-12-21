-- Chunks and documents of each topic.
SELECT t.topic,
       count(*) AS chunks,
       count(DISTINCT c.locator) AS documents
FROM kb_topics AS t JOIN kb_chunks AS c USING (chunk_id)
GROUP BY t.topic
ORDER BY chunks DESC, t.topic;
