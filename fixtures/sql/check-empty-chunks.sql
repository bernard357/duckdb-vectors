-- Chunks of fewer than 3 words: a heading with no body, or a page that did not transcode.
SELECT chunk_id, locator, words, left(text, 80) AS text
FROM kb_chunks
WHERE words < 3
ORDER BY locator, chunk_id;
