SELECT series_id, t, value FROM read_parquet('{FILE}') WHERE {WHERE}
