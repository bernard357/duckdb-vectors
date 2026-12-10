-- Chunks and words of each document, the largest first.
SELECT source, document_title, chunks, words
FROM kb_documents
ORDER BY words DESC, source;
