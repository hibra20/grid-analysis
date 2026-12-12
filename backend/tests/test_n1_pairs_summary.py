"""The n-1 overload pairs are stored once at import and read back identically to the raw-cell aggregate."""

from contextlib import closing

from app.simulation import gridlens_store as raw
from app.simulation.store import ScenarioStore
from tests import large_dataset


def test_stored_pairs_match_the_raw_cells(tmp_path):
    path = tmp_path / 'pairs.sqlite3'
    large_dataset.build(path, branches=40, cases=2, contingencies=8, window=24)
    with closing(ScenarioStore(path)) as store:
        db = store.db
        sweeps = db.execute("SELECT id, assessment_id, case_id, kind FROM assessment_results WHERE kind IN ('n-1', \"(n-1)'\")").fetchall()
        assert sweeps
        compared = 0
        for result_id, assessment, case, kind in sweeps:
            assert db.execute("SELECT json_extract(metadata, '$.n1_pairs') FROM assessment_results WHERE id=?", (result_id,)).fetchone()[0] == 1
            scenario = f'{assessment}-{case}'
            stored = {limit: raw.n1_pairs(db, scenario, kind, limit=limit) for limit in (3, 10_000)}
            filtered = raw.n1_pairs(db, scenario, kind, limit=10_000, equipment='line')
            # Without the mark the endpoint falls back to aggregating the raw cells, as for older databases.
            db.execute("UPDATE assessment_results SET metadata=json_remove(metadata, '$.n1_pairs') WHERE id=?", (result_id,))
            for limit, result in stored.items():
                assert result == raw.n1_pairs(db, scenario, kind, limit=limit), limit
            assert filtered == raw.n1_pairs(db, scenario, kind, limit=10_000, equipment='line')
            stored = stored[10_000]
            compared += len(stored['pairs'])
        assert compared > 0, 'the synthetic sweeps must overload at least one branch'
