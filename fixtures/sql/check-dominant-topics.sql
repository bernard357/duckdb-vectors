-- Topics carried by more than 30% of the chunks: they separate nothing.
SELECT topic, count(*) AS chunks,
       round(100.0 * count(*) / (SELECT count(*) FROM kb_chunks), 1) AS percent
FROM kb_topics
GROUP BY topic
HAVING count(*) > 0.3 * (SELECT count(*) FROM kb_chunks)
ORDER BY chunks DESC;
