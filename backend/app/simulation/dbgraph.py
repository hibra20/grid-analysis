"""A generic picture of an open results database: its tables, how they refer to each other and what they hold.

Everything is read from the file itself (sqlite_master, PRAGMAs and a few counts), so it also describes databases of
other layouts. A relation is either declared (FOREIGN KEY) or recognised by a key column that carries the name of
a well-known key (run_id, assessment_id, ...) and the table that owns that key. Counts of big tables stop at CAP.
"""

from datetime import datetime, timezone
from pathlib import Path

from app.simulation import values

CAP = 1_000_000
# key column name -> table that owns it; used only when the table exists and has no declared reference for the column
KEYS = {
    "run_id": "analysis_runs", "analysis_run_id": "analysis_runs", "assessment_id": "gl_assessments",
    "analysis_id": "gl_assessments", "scenario_id": "pf_scenarios", "import_id": "rd_imports",
    "series_id": "analysis_series", "asset_id": "gl_assets",
}
GROUPS = (("gl_", "Study and equipment"), ("pf_", "Scenarios and time"), ("analysis_", "Result series"),
          ("rd_", "Redispatch"), ("map_", "Network map"))


def _group(name):
    return next((label for prefix, label in GROUPS if name.startswith(prefix)), "Other")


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

    if "gl_assessments" in have:
        add("Analyses", "SELECT COUNT(*) FROM gl_assessments")
    if "pf_scenarios" in have:
        add("Scenarios", "SELECT COUNT(*) FROM pf_scenarios")
    if "analysis_runs" in have:
        add("Runs", "SELECT COUNT(*) FROM analysis_runs")
    if "analysis_elements" in have:
        for row in db.execute("SELECT type,COUNT(DISTINCT id) FROM analysis_elements GROUP BY type ORDER BY 2 DESC"):
            items.append({"label": f"Equipment: {row[0]}", "value": row[1], "unit": ""})
    if "analysis_metrics" in have:
        for row in db.execute("SELECT id,MIN(unit) FROM analysis_metrics GROUP BY id ORDER BY id"):
            items.append({"label": f"Measurement: {row[0]}", "value": row[1] or "", "unit": ""})
    if "pf_run_times" in have:
        for label, function in (("First time (UTC)", "MIN"), ("Last time (UTC)", "MAX")):
            moment = _scalar(db, f"SELECT {function}(t) FROM pf_run_times")
            if moment is not None:
                items.append({"label": label, "unit": "",
                              "value": datetime.fromtimestamp(moment, timezone.utc).strftime("%Y-%m-%d %H:%M")})
    if "rd_imports" in have:
        add("Redispatch deliveries", "SELECT COUNT(*) FROM rd_imports")
    return items


def graph(db, path):
    tables = [r[0] for r in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    nodes, edges = [], {}
    for table in tables:
        quoted = '"' + table.replace('"', '""') + '"'
        columns = [{"name": c[1], "type": c[2], "key": bool(c[5])} for c in db.execute(f"PRAGMA table_info({quoted})")]
        nodes.append({"id": table, "group": _group(table), "columns": columns,
                      "indexes": len(db.execute(f"PRAGMA index_list({quoted})").fetchall()), **_count(db, table)})
        declared = set()
        for fk in db.execute(f"PRAGMA foreign_key_list({quoted})"):
            declared.add(fk[3])
            if fk[2] in tables and fk[2] != table:
                found = edges.setdefault((table, fk[2]), {"from": table, "to": fk[2], "columns": [], "declared": True})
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
