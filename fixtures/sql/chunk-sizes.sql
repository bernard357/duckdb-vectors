-- How many chunks fall in each size band, in words.
SELECT CASE
           WHEN words < 3 THEN '0-2'
           WHEN words < 50 THEN '3-49'
           WHEN words < 200 THEN '50-199'
           WHEN words < 500 THEN '200-499'
           WHEN words <= 1000 THEN '500-1000'
           ELSE 'over 1000'
       END AS band,
       min(words) AS smallest,
       count(*) AS chunks
FROM kb_chunks
GROUP BY band
ORDER BY smallest;
