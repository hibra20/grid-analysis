-- Series ids are assigned metric by metric: element = (series_id - 1) % N, metric = (series_id - 1) // N.
WITH wide AS (
  SELECT (series_id - 1) % {N} AS e, t,
         max(value) FILTER (WHERE (series_id - 1) // {N} = 0) AS p,
         max(value) FILTER (WHERE (series_id - 1) // {N} = 1) AS q,
         max(value) FILTER (WHERE (series_id - 1) // {N} = 2) AS i,
         max(value) FILTER (WHERE (series_id - 1) // {N} = 3) AS u
  FROM read_parquet('{FILE}') WHERE {WHERE} GROUP BY e, t)
SELECT count(*) AS pairs, corr(p, q) AS pq, corr(p, i) AS pi, corr(p, u) AS pu, corr(q, i) AS qi, corr(q, u) AS qu,
       corr(i, u) AS iu
FROM wide WHERE p IS NOT NULL AND q IS NOT NULL AND i IS NOT NULL AND u IS NOT NULL
