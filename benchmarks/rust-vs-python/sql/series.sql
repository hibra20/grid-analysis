SELECT series_id, t, value FROM read_parquet('{FILE}') WHERE {WHERE} ORDER BY series_id, t
