-- Chunks whose text is repeated elsewhere: they crowd the results with one passage.
SELECT chunk_id, locator, left(text, 80) AS text
FROM kb_chunks
WHERE words > 0
  AND md5(text) IN (
      SELECT md5(text) FROM kb_chunks WHERE words > 0
      GROUP BY md5(text) HAVING count(*) > 1
  )
ORDER BY text, chunk_id;
