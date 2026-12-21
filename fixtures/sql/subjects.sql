-- Chunks and documents of each SKOS subject.
SELECT s.subject,
       count(*) AS chunks,
       count(DISTINCT c.locator) AS documents
FROM kb_subjects AS s JOIN kb_chunks AS c USING (chunk_id)
GROUP BY s.subject
ORDER BY chunks DESC, s.subject;
