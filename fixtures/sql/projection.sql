-- The fields the index was embedded with, before and after the chunk text.
SELECT placement, label, path, bm25
FROM kb_projection
ORDER BY placement, label;
