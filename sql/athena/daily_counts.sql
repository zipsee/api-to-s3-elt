-- Rows per day and per borough for one week. The "date" filter is what lets partition
-- projection prune to 7 prefixes instead of listing the whole table.
SELECT
    "date",
    borough,
    count(*)                   AS requests,
    count(DISTINCT unique_key) AS distinct_keys
FROM nyc311_raw
WHERE "date" BETWEEN '2026-12-14' AND '2026-12-20'
GROUP BY 1, 2
ORDER BY 1, 3 DESC;
