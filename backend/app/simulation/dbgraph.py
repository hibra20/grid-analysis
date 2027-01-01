"""A generic picture of an open results database: its tables, how they refer to each other and what they hold.

Everything is read from the file itself (sqlite_master, PRAGMAs and a few counts), so it also describes databases of
other layouts. A relation is either declared (FOREIGN KEY) or recognised by a key column that carries the name of
a well-known key (run_id, assessment_id, ...) and the table that owns that key. Counts of big tables stop at CAP.
"""

from datetime import datetime, timezone
from pathlib import Path

from app.analysis import metadata
from app.simulation import values
from app.simulation.names import EARLIER, current

CAP = 1_000_000
# key column name -> table that owns it; used only when the table exists and has no declared reference for the column
KEYS = {
    "run_id": "analysis_runs", "analysis_run_id": "analysis_runs", "assessment_id": "assessments",
    "analysis_id": "assessments", "scenario_id": "scenarios", "import_id": "redispatch_imports",
    "series_id": "analysis_series", "asset_id": "assets",
}
# By the prefix a table had before it was renamed, or still has in its name.
GROUPS = (("gl_", "Study and equipment"), ("pf_", "Scenarios and time"), ("analysis_", "Result series"),
          ("rd_", "Redispatch"), ("map_", "Network map"))


def _group(name):
    if name in metadata.STORED:
        return "Study and equipment" if name in ("equipment", "result_keys", "quantities", "result_equipment") else "Result series"
    return next((label for prefix, label in GROUPS if EARLIER.get(name, name).startswith(prefix)), "Other")


def _count(db, table):
    quoted = '"' + table.replace('"', '""') + '"'
    found = db.execute(f"SELECT COUNT(*) FROM (SELECT 1 FROM {quoted} LIMIT {CAP + 1})").fetchone()[0]
    return {"rows": min(found, CAP), "exact": found <= CAP}


def _scalar(db, sql, params=()):
    try:
        row = db.execute(sql, params).fetchone()
        return row[0] if row else None
    except Exception:
        return None


def _content(db, tables):
    """What the study holds, in a few numbers; each part appears only if the file has the table."""
    have = set(tables)
    items = []

    def add(label, sql, unit=""):
        value = _scalar(db, sql)
        if value is not None:
            items.append({"label": label, "value": value, "unit": unit})

    if "assessments" in have:
        add("Analyses", "SELECT COUNT(*) FROM assessments")
    if "scenarios" in have:
        add("Scenarios", "SELECT COUNT(*) FROM scenarios")
    if "analysis_runs" in have:
        add("Runs", "SELECT COUNT(*) FROM analysis_runs")
    if have & {"analysis_elements", "run_equipment"}:
        for row in db.execute("SELECT type,COUNT(DISTINCT id) FROM analysis_elements GROUP BY type ORDER BY 2 DESC"):
            items.append({"label": f"Equipment: {row[0]}", "value": row[1], "unit": ""})
    if "analysis_metrics" in have:
        for row in db.execute("SELECT id,MIN(unit) FROM analysis_metrics GROUP BY id ORDER BY id"):
            items.append({"label": f"Measurement: {row[0]}", "value": row[1] or "", "unit": ""})
    if "run_times" in have:
        for label, function in (("First time (UTC)", "MIN"), ("Last time (UTC)", "MAX")):
            moment = _scalar(db, f"SELECT {function}(t) FROM run_times")
            if moment is not None:
                items.append({"label": label, "unit": "",
                              "value": datetime.fromtimestamp(moment, timezone.utc).strftime("%Y-%m-%d %H:%M")})
    if "redispatch_imports" in have:
        add("Redispatch deliveries", "SELECT COUNT(*) FROM redispatch_imports")
    return items


def graph(db, path):
    # Current names are shown; the structure and counts are read from the tables as the file has them.
    stored = {current(r[0]): r[0] for r in db.execute(
        "SELECT name FROM main.sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    tables = sorted(stored)
    nodes, edges = [], {}
    for table in tables:
        quoted = '"' + stored[table].replace('"', '""') + '"'
        columns = [{"name": c[1], "type": c[2], "key": bool(c[5])} for c in db.execute(f"PRAGMA table_info({quoted})")]
        nodes.append({"id": table, "group": _group(table), "columns": columns,
                      "indexes": len(db.execute(f"PRAGMA index_list({quoted})").fetchall()), **_count(db, stored[table])})
        declared = set()
        for fk in db.execute(f"PRAGMA foreign_key_list({quoted})"):
            declared.add(fk[3])
            parent = current(fk[2])
            if parent in tables and parent != table:
                found = edges.setdefault((table, parent), {"from": table, "to": parent, "columns": [], "declared": True})
                found["columns"].append(fk[3])
        for column in columns:
            target = KEYS.get(column["name"])
            if target and target != table and target in tables and column["name"] not in declared:
                found = edges.setdefault((table, target), {"from": table, "to": target, "columns": [], "declared": False})
                if column["name"] not in found["columns"]:
                    found["columns"].append(column["name"])
    folder = values.folder(path)
    files = sorted(folder.glob("*.parquet")) if folder.is_dir() else []
    return {
        "path": str(path), "name": Path(path).name,
        "bytes": Path(path).stat().st_size if Path(path).is_file() else None,
        "layout": _scalar(db, "PRAGMA user_version"),
        "nodes": nodes, "edges": list(edges.values()), "content": _content(db, tables),
        "values": {"folder": folder.name, "files": len(files), "bytes": sum(f.stat().st_size for f in files)},
    }
