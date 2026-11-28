SELECT {BUCKET} AS bucket, count(value) AS n, min(value) AS min, max(value) AS max, avg(value) AS mean
FROM read_parquet('{FILE}') WHERE {WHERE} GROUP BY bucket ORDER BY bucket
