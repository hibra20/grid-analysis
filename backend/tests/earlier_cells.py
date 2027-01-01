"""Puts the n-1 cells of a database where they were before layout 27: in the SQLite tables of the result."""

from app.simulation import sweeps, values


def in_sqlite(db):
    """Every n-1 result without its file, with the rows an import before layout 27 wrote."""
    for (result_id,) in db.execute('SELECT result_id FROM sweep_values').fetchall():
        file = str(sweeps.location(db, result_id)[0])
        with values._instance().cursor() as cursor:
            def rows(sql, *params):
                return cursor.execute(sql, [file, *params]).fetchall()
            db.executemany('INSERT INTO result_pairs(result_id,contingency_id,t) VALUES(?,?,?)', (
                (result_id, *row) for row in rows('SELECT contingency_id,t FROM read_parquet(?) WHERE column_id=-1')))
            absent = set(rows("SELECT column_id,t FROM read_parquet(?) WHERE state='missing_column'"))
            times = [t for (t,) in db.execute('SELECT t FROM result_times WHERE result_id=?', (result_id,))]
            db.executemany('INSERT INTO result_time_columns(result_id,t,column_id) VALUES(?,?,?)', (
                (result_id, t, column) for (column,) in db.execute(
                    'SELECT column_id FROM result_columns WHERE result_id=?', (result_id,)).fetchall()
                for t in times if (column, t) not in absent))
            db.executemany('INSERT INTO result_values(result_id,t,contingency_id,column_id,value,code,state) VALUES(?,?,?,?,?,?,?)', (
                (result_id, *row) for row in rows("SELECT t,contingency_id,column_id,value,code,state FROM read_parquet(?) "
                                                  "WHERE column_id<>-1 AND contingency_id<>''")))
        db.execute('DELETE FROM sweep_values WHERE result_id=?', (result_id,))
        db.execute('DELETE FROM n1_times WHERE result_id=?', (result_id,))
