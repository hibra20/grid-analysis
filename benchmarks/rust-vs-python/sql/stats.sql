SELECT count(value) AS n, min(value) AS min, max(value) AS max, avg(value) AS mean,
       quantile_cont(value, 0.25) AS q25, quantile_cont(value, 0.5) AS median, quantile_cont(value, 0.75) AS q75
FROM read_parquet('{FILE}') WHERE {WHERE}
