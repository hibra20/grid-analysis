"""The generic picture of a results database: tables, relations and contents read from the file itself."""

from app.simulation import dbgraph
from app.simulation.store import ScenarioStore


def test_an_empty_database_still_describes_its_structure(tmp_path):
    store = ScenarioStore(str(tmp_path / "empty.sqlite3"))
    try:
        found = dbgraph.graph(store.db, store.path)
    finally:
        store.close()
    tables = {n["id"]: n for n in found["nodes"]}
    assert {"analysis_runs", "analysis_series", "gl_assessments", "pf_scenarios"} <= set(tables)
    assert all(n["rows"] == 0 and n["exact"] for n in found["nodes"] if n["id"] == "analysis_series")
    assert tables["analysis_series"]["group"] == "Result series" and tables["gl_elements"]["group"] == "Study and equipment"
    assert any(c["name"] == "run_id" for c in tables["analysis_series"]["columns"])
    edges = {(e["from"], e["to"]): e for e in found["edges"]}
    assert edges[("analysis_series", "analysis_metrics")]["declared"] is True
    assert {"run_id", "metric_id"} <= set(edges[("analysis_series", "analysis_metrics")]["columns"])
    assert edges[("pf_scenario_runs", "pf_scenarios")]["columns"] == ["scenario_id"]  # one line per pair of tables
    assert all(e["from"] in tables and e["to"] in tables and e["from"] != e["to"] for e in found["edges"])
    assert found["values"]["files"] == 0 and found["name"] == "empty.sqlite3"


def test_counts_and_contents_follow_the_data(tmp_path):
    store = ScenarioStore(str(tmp_path / "data.sqlite3"))
    db = store.db
    db.execute("INSERT INTO gl_assessments(id,native_run_id,project,study_case,engine_version,created_at,settings,configuration,mode,status) "
               "VALUES('a','native','P','S','1','2026-01-01','{}','{}','test','complete')")
    db.execute("INSERT INTO pf_jobs(id,kind,payload,status,created_at) VALUES('a-C1','scenario','{}','completed','2026-01-01')")
    db.execute("INSERT INTO pf_scenarios VALUES('a-C1','Case 1','P','S','[]','2026-01-01','a')")
    db.execute("INSERT INTO analysis_runs VALUES('r','r','P','S','test','completed')")
    db.execute("INSERT INTO pf_run_times VALUES('r',0,NULL,0,NULL,NULL,0)")
    for element in "LBG":
        db.execute("INSERT INTO gl_elements VALUES('a',?,?,'ElmLne','x','A',110,NULL)", (element, element))
    db.commit()
    try:
        found = dbgraph.graph(db, store.path)
    finally:
        store.close()
    count = {n["id"]: n["rows"] for n in found["nodes"]}
    assert count["pf_scenarios"] == 1 and count["gl_elements"] == 3
    content = {c["label"]: c["value"] for c in found["content"]}
    assert content["Scenarios"] == 1 and content["Analyses"] == 1
    assert content["First time (UTC)"] == "1970-01-01 00:00"


def test_counts_stop_at_the_cap(tmp_path, monkeypatch):
    store = ScenarioStore(str(tmp_path / "big.sqlite3"))
    try:
        monkeypatch.setattr(dbgraph, "CAP", 3)
        store.db.execute("CREATE TABLE extra(x INTEGER)")
        store.db.executemany("INSERT INTO extra VALUES(?)", [(i,) for i in range(10)])
        store.db.commit()
        node = next(n for n in dbgraph.graph(store.db, store.path)["nodes"] if n["id"] == "extra")
    finally:
        store.close()
    assert (node["rows"], node["exact"]) == (3, False)
