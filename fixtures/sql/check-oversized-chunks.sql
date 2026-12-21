-- Chunks of more than 1,000 words: the end falls out of the window of most models.
SELECT chunk_id, locator, words
FROM kb_chunks
WHERE words > 1000
ORDER BY words DESC;
