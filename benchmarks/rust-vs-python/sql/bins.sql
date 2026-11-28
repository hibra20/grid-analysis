WITH v AS MATERIALIZED (SELECT value FROM read_parquet('{FILE}') WHERE {WHERE} AND value IS NOT NULL),
r AS (SELECT min(value) AS lo, max(value) AS hi, count(*) AS total, var_pop(value) AS variance FROM v)
SELECT least({BINS} - 1, CAST(floor((value - lo) / CASE WHEN hi > lo THEN (hi - lo) / {BINS} ELSE 1 END) AS BIGINT)) AS bin,
       count(*) AS n, avg(value) AS x, any_value(lo) AS lo, any_value(hi) AS hi, any_value(variance) AS variance
FROM v, r GROUP BY bin ORDER BY bin
