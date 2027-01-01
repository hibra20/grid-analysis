"""The master data GridHorizon exports, read back as an equipment list: from the map, or from the network window.

What the workbook holds beyond an ordinary list comes along: the codes of the map, so that outages still find their
equipment, the levels of the stations, the sides of the transformers, and rated values.
"""
from __future__ import annotations

import json
import re
import uuid
from collections import Counter

from .names import norm_key, number, same_voltage, usual_voltage

_COLUMNS = {
    "code": ("Equipment_ID", "id", "Map_ID"), "mrid": ("mRID", "mRID CGMES", "mRID OPC"), "type": ("Type", "kind"), "name": ("Name",),
    "kv": ("Voltage_kV", "Voltages_kV"), "said": ("Selection",), "a": ("Station_1", "Station", "Substation"), "b": ("Station_2",), "tso": ("Operator", "TSO"),
    "lat": ("Latitude",), "lon": ("Longitude",), "nodes": ("nodes",), "to": ("Connected_to",), "site": ("substation id",),
    "length_km": ("Length_km",), "current_limit_A": ("Current_Limit_A",), "temporary_limits": ("Temporary_Limits",),
    "power_limit_MVA": ("Power_Limit_MVA",), "ratedU": ("Rated_kV", "ratedU"), "ratedS": ("Rated_MVA", "ratedS"), "eic": ("EIC",),
    "conductor": ("Conductor",), "r": ("R_Ohm",), "x": ("X_Ohm",),
}
_VALUES = ("length_km", "current_limit_A", "temporary_limits", "power_limit_MVA", "ratedU", "ratedS", "eic", "conductor", "r", "x")
_KINDS = {"line": "LINE", "circuit": "LINE", "tieline": "TIE", "dcline": "DCL", "transformer": "TRA", "busbar": "BAR", "substation": "SUB",
          "station": "NODE", "foreign": "NODE", "multipodnode": "JOINT", "bordernode": "JOINT"}
_SHEETS = {"lines": "LINE", "transformers": "TRA", "busbars": "BAR", "stations": "SUB", "substations": "SUB"}
_DEVICES = {"productionunit", "generatingfield", "generator", "load", "capacitor", "condenser", "reactor", "svc", "converter", "equivalentinjection",
            "hydro", "nuclear", "powerelectronics", "solar", "thermal", "wind", "windoffshore"}
_UNUSED = {"guide", "measures", "projects", "selection", "switches", "furtherequipment", "voltagelevels", "quality", "kpis", "multipods", "coverage", "cgmescheck"}
_NODE = re.compile(r"(.+) (\d+) kV(?: \(.*\))?")
JOINTS = ("Multipod node ", "X-node ")


def _text(value) -> str:
    return str(int(value) if isinstance(value, float) and value.is_integer() else "" if value is None else value).strip()


def _levels(value) -> list[float]:
    return [v for part in _text(value).split("/") if (v := number(part))]


def _table(rows):
    """(columns, rows) of a sheet that has the columns of an export."""
    for at, (row, values) in enumerate(rows[:60]):
        keys = [norm_key(_text(v)) for v in values]
        found = {field: [keys.index(norm_key(n)) for n in names if norm_key(n) in keys] for field, names in _COLUMNS.items()}
        if found["name"] and (found["code"] or found["mrid"]) and "elementid" not in keys:
            return {f: c for f, c in found.items() if c}, rows[at + 1:]
    return None


def _entries(name, rows):
    """The equipment of one sheet, each as its fields and what kind it is."""
    table = _table(rows) if norm_key(name) not in _UNUSED else None
    if table is None:
        return []
    columns, rows = table
    if "type" in columns and not columns.keys() & {"a", "nodes", "to", "site"}:
        return []  # the sheet of an outage plan that only helps to choose equipment
    out = []
    for _, values in rows:
        e = {f: next((values[c] for c in places if c < len(values) and _text(values[c])), "") for f, places in columns.items()}
        said, kind = norm_key(_text(e.get("type"))), None
        if "type" in columns:
            kind = _KINDS.get(said) or ("DEVICE" if said in _DEVICES or said == "busbar" else None)
            if kind == "BAR" and "to" in columns:
                kind = "DEVICE"  # a busbar of an equipment list, drawn beside its station
        if kind is None and not (said and "type" in columns):
            kind = _SHEETS.get(norm_key(name))
        if kind and any(_text(e.get(f)) for f in ("name", "code", "mrid", "a")):
            out.append({f: e.get(f, "") for f in _COLUMNS} | {"kind": kind})
    return out


def _same(a, b) -> bool:
    return all(norm_key(_text(a[f])) == norm_key(_text(b[f])) for f in ("name", "a", "b"))


def _identity(e) -> str:
    mrid = _text(e["mrid"]).split(",")[0].strip()
    return _text(e["code"]) or mrid if e["kind"] == "NODE" else mrid or _text(e["code"])  # the levels of a station share its mRID


def _differs(a, b) -> bool:
    return not _same(a, b) or any(_text(a[f]) != _text(b[f]) for f in ("kv", "tso", "eic", "length_km", "current_limit_A") if _text(a[f]) and _text(b[f]))


def split_node(node):
    found = _NODE.fullmatch(node)
    return (found[1], float(found[2])) if found else (node, None)


def _direct(line, stations) -> bool:
    """A line of direct current: its voltage is neither that of its ends nor a usual one."""
    kv, given = line["kv"], [level for _, level in line["ends"] if level]
    if not kv or line["type"] == "DCL" or given:
        return bool(kv) and (line["type"] == "DCL" or not any(same_voltage(kv, level) for level in given))
    return usual_voltage(kv) != kv and not any(same_voltage(kv, level, 0.05) for s in stations.values() for level in s["levels"])


def _gathered(sheets, notes):
    """The rows that count. The same equipment can stand in several sheets of an export."""
    tables = {name: found for name, rows in sheets.items() if (found := _entries(name, rows))}
    keys = {norm_key(name): name for name in tables}
    first = {keys[k] for k in (("assets", "stations") if "assets" in keys else ("lines", "transformers", "busbars", "stations", "substations", "plantsanddevices")) if k in keys}
    main = [name for name in tables if name in first or not first]
    drawn_only = "assets" in keys
    rows, known, repeated, others, only, changed = [], {}, 0, Counter(), Counter(), Counter()
    for name in [*main, *(n for n in tables if n not in main)]:
        here = {}
        for e in tables[name]:
            key = (e["kind"] in ("SUB", "NODE", "BAR", "JOINT"), _identity(e))
            there = known.get(key) if key[1] else None
            if name in main and there is not None and _same(e, there):
                repeated += 1
                continue
            if name not in main and drawn_only and key[1]:
                # these sheets hold every section of the files, the first ones what was drawn from them
                changed[name] += bool(e["said"]) and any(norm_key(_text(e[f])) not in norm_key(_text(e["said"])) for f in ("name", "a", "b"))
                there = here.setdefault(key, e)
                if there is e or _same(e, there):
                    continue
            elif name not in main:
                if there is not None and norm_key(_text(e["name"])) == norm_key(_text(there["name"])):
                    others[name] += _differs(e, there)
                    continue
                if not key[1] and e["kind"] == "SUB" and any(
                        norm_key(split_node(_text(r["name"]))[0]) == norm_key(_text(e["name"])) for r in rows if r["kind"] in ("SUB", "NODE")):
                    continue
                only[name] += 1
            if there is not None or not key[1]:  # a copied row, or one written by hand
                e.update(mrid="", code="")
                e["id"] = str(uuid.uuid5(uuid.NAMESPACE_OID, "|".join(_text(e[f]) for f in ("kind", "name", "a", "b", "kv"))))
            else:
                e["id"] = key[1]
                known[key] = e
            e["sheet"] = name
            rows.append(e)
    if repeated:
        notes.append((f"{repeated} rows stand in the workbook twice; the first of each counts.", None))
    for name, count in only.items():
        notes.append((f"{count} rows stand only in the sheet “{name}” and are taken along.", "If equipment is to go, delete it there as well."))
    for name, count in others.items():
        if not count:
            continue
        notes.append((f"{count} rows of the sheet “{name}” differ from the sheet the equipment has of its own, which counts.",
                      "Make changes in the sheets Lines, Transformers, Busbars and Stations."))
    for name, count in changed.items():
        if count:
            notes.append((f"{count} rows of the sheet “{name}” were changed, but in this workbook the sheets Assets and Stations count.",
                          "Make the changes there. New rows may stand in any sheet."))
    return rows


def read(sheets, notes):
    """The rows of the sheets as an equipment list, or None if this is no export of GridHorizon.

    ``notes`` takes what should be said about the workbook, with what helps."""
    rows = _gathered(sheets, notes)
    if not rows:
        return None
    elements, stations, joints, nodes, unfinished = [], {}, set(), {}, 0

    def station(name, tso="", **more):
        if not name:
            return None
        s = stations.setdefault(norm_key(name), {"name": name, "tso": "", "id": "", "code": "", "place": None, "levels": {}})
        for key, value in {"tso": tso, **more}.items():
            s[key] = s[key] or value
        return s

    for e in rows:
        name, tso, place = _text(e["name"]), _text(e["tso"]), (number(e["lat"]), number(e["lon"]))
        place = place if None not in place else None
        if e["kind"] == "SUB":
            s = station(name, tso, id=e["id"], code=_text(e["code"]), place=place)
            for kv in _levels(e["kv"]):
                s["levels"].setdefault(kv, "")
        elif e["kind"] == "NODE":
            plain, kv = split_node(name)
            nodes[name] = plain, kv or number(e["kv"])
            s = station(plain, tso, id=_text(e["mrid"]) or _text(e["site"]), code=_text(e["site"]), place=place)
            if nodes[name][1]:
                s["levels"].setdefault(nodes[name][1], _text(e["code"]))
        elif e["kind"] == "BAR":
            s = station(_text(e["a"]) or split_node(name)[0], tso)
            for kv in _levels(e["kv"]):
                s["levels"][kv] = s["levels"].get(kv) or _text(e["code"])
        elif e["kind"] == "JOINT":
            joints.add(name)
            nodes[name] = name, None
    for e in rows:
        if e["kind"] not in ("LINE", "TIE", "DCL", "TRA", "DEVICE"):
            continue
        try:
            ends = json.loads(e["nodes"]) if e["nodes"] else [t for f in ("a", "b") if (t := _text(e[f]))]
        except (TypeError, ValueError):
            ends = []
        if not e["nodes"]:  # stations stand here without their voltage; only a node between lines has it in its name
            joints.update(n for n in ends if n.startswith(JOINTS) or n not in nodes and split_node(n)[1])
        ends, levels = [(n, None) if n in joints else nodes.get(n) or split_node(str(n)) for n in ends], _levels(e["kv"])
        line = e["kind"] in ("LINE", "TIE", "DCL")
        found = {"id": e["id"], "code": _text(e["code"]), "type": e["kind"], "name": _text(e["name"]) or e["id"], "tso": _text(e["tso"]) or "?",
                 "kv": levels[0] if levels else None, "ends": ends, "values": {f: e[f] for f in _VALUES if _text(e[f])}}
        if line:
            unfinished += len(ends) > 2
            if _direct(found, stations):  # it ends at the highest level of the station, not at one of its own voltage
                found["type"], found["ends"] = "DCL", [(n, kv or max(stations.get(norm_key(n), {"levels": {}})["levels"], default=None)) for n, kv in ends]
        elif e["kind"] == "TRA":
            sides = [end for end in ends if end[1]] if e["nodes"] else [(ends[0][0], kv) for kv in levels] if ends else []
            found["ends"] = sorted(dict.fromkeys(sides), key=lambda s: -s[1])
            found["kv"] = max((kv for _, kv in found["ends"]), default=found["kv"])
        else:
            found.update(device=_text(e["type"]), to=_text(e["to"]))
        if e["kind"] != "DEVICE":
            for name, _ in ends:
                if name not in joints:
                    station(name, "" if e["kind"] == "TIE" else _text(e["tso"]))
        elements.append(found)
    if unfinished:
        notes.append((f"{unfinished} lines have more than two ends. They are drawn between the first two.",
                      "Give every leg a row of its own that ends at the same “Multipod node …”."))
    return elements, list(stations.values()), joints
