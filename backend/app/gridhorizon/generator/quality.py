from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from datetime import datetime

from ..progress import log
from .assets import DERIVED
from .graph import LINE_KINDS
from .layout import components
from .names import km, same_voltage

SEVERITIES = ("error", "warning", "info")
_ASSIGNED = ("derived", "nearest", "name contains")


def _date(text):
    for form in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(str(text)[:10], form)
        except ValueError:
            pass
    return None


class Checker:
    def __init__(self, gb, data, created, delivery=(), unread=()):
        self.gb, self.d, self.created, self.delivery, self.unread, self.issues = gb, data, created, delivery, unread, []
        self.by_id = {n["id"]: n for n in data["nodes"]}

    def add(self, category, severity, code, message, assets=(), nodes=()):
        self.issues.append({"id": f"Q{len(self.issues) + 1:04d}", "category": category, "severity": severity, "code": code,
                            "message": message, "assets": [a for a in assets if a], "nodes": [n for n in nodes if n]})

    def run(self):
        for check in (self.files, self.completeness, self.identity, self.topology, self.voltage, self.transformers, self.multipod,
                      self.generation, self.geography, self.countries, self.sources, self.model_dates):
            before = len(self.issues)
            check()
            found = self.issues[before:]
            log(f"{check.__name__.replace('_', ' ').capitalize()}: {len(found) or 'nothing'} to report",
                "warning" if any(i["severity"] != "info" for i in found) else "")
        return self.issues, self.kpis()

    def files(self):
        listed = self.gb.list
        for i in self.delivery:
            self.add("Files", i.severity, "file", f"{i.sheet}: {i.message}" + (f" ({i.found})" if i.found else ""))
        for name in self.unread:
            self.add("Files", "warning", "excel_ignored", f"{name} has no sheet with the column ELEMENT ID and is not used")
        if self.gb.unknown:
            self.add("Files", "warning", "unknown_tso", f"unknown TSO: {', '.join(self.gb.unknown)}. Available: {', '.join(sorted(self.gb.available))}")
        for name, tso in self.gb.unused:
            self.add("Files", "info", "model_not_selected", f"{name} is not used: TSO {tso} is not selected")
        if self.gb.shared_border:
            self.add("Files", "info", "models_connected", f"{self.gb.shared_border} border node(s) shared by several CGMES models; their tie lines are connected")
        if listed.files and listed.missing:
            self.add("Files", "info", "excel_columns", f"The Excel list has no column {', '.join(listed.missing)}")
        if listed.swapped:
            self.add("Files", "info", "coordinates_swapped", "Latitude and Longitude were swapped in the Excel list and are corrected")
        if listed.impossible:
            self.add("Files", "warning", "coordinates_impossible", f"{len(listed.impossible)} row(s) of the Excel list have no possible latitude "
                     f"and longitude; they are not used: {', '.join(listed.impossible[:5])}")

    def completeness(self):
        reported = {r[0] for r in self.d["report"]}
        for m in sorted({e["id"] for e in self.gb.own} - reported):
            self.add("Completeness", "error", "not_reported", f"OPC element {m} neither drawn nor explained")
        for r in self.d["report"]:
            if r[4] == "MISSING":
                self.add("Completeness", "error", "missing", f"{r[2]} '{r[3]}' ({r[0]}): {r[5]}")
        for (kind, why), n in sorted(Counter((r[2], r[5]) for r in self.d["report"] if r[4] == "not drawn").items()):
            self.add("Completeness", "info", "type_not_drawn", f"{n} OPC element(s) of ELEMENT-TYPE {kind} are not displayed: {why}")
        listed = self.gb.list
        if listed.duplicates:
            self.add("Completeness", "warning", "duplicate_id", f"{len(listed.duplicates)} ELEMENT ID(s) occur more than once in "
                     f"the Excel list; the first row counts: {', '.join(list(listed.duplicates)[:5])}")
        if listed.without_id:
            self.add("Completeness", "warning", "row_without_id", f"{listed.without_id} row(s) of the Excel list have no ELEMENT ID")
        for r in self.d["cgmes_report"]:
            if r[0] == "not drawn":
                self.add("Completeness", "warning", "not_connected", f"{r[7]} '{r[6]}' ({r[4]}) is not drawn: {r[11]}")

    def identity(self):
        by_id, same = defaultdict(list), defaultdict(list)
        for l in self.d["links"]:
            if l["kind"] not in LINE_KINDS:
                continue
            if l["how"] != DERIVED and l["mRID"]:
                by_id[l["mRID"]].append(l)
            same[tuple(sorted((l["source"], l["target"]))), l["name"]].append(l)
        for m, ls in by_id.items():
            if len(ls) > 1 and not all("section" in l["name"] for l in ls):
                self.add("Identity", "error", "duplicate_edge", f"mRID {m} ('{ls[0]['name']}') drawn {len(ls)} times",
                         [ls[0].get("aid")], [ls[0]["source"], ls[0]["target"]])
        for (pair, name), ls in same.items():
            if len(ls) > 1 and len({l["mRID"] for l in ls}) < len(ls):
                self.add("Identity", "warning", "parallel_same_name", f"{len(ls)} parallel edges '{name}' with repeated mRID",
                         [l.get("aid") for l in ls], pair)

    def topology(self):
        around = {k: set() for k in self.by_id}
        for l in self.d["links"]:
            if l["source"] == l["target"]:
                self.add("Topology", "error", "self_loop", f"'{l['name']}' starts and ends at {l['source']}", [l.get("aid")], [l["source"]])
            around[l["source"]].add(l["target"])
            around[l["target"]].add(l["source"])
        for n in self.d["nodes"]:
            if n["kind"] == "Station" and n["deg"] == 0:
                self.add("Topology", "warning", "isolated_station", f"station {n['id']} has no connection", nodes=[n["id"]])
        parts = [[k for k in sorted(part) if self.by_id[k]["kind"] == "Station" and self.by_id[k]["deg"]] for part in components(self.by_id, around)]
        for part in sorted(filter(None, parts), key=len, reverse=True)[1:]:
            self.add("Topology", "warning", "island", f"{len(part)} station(s) not connected to the main network: "
                     + ", ".join(part[:6]) + (" …" if len(part) > 6 else ""), nodes=part)

    def voltage(self):
        read, unknown = [], []
        for n in self.d["nodes"]:
            if n["kind"] == "Station":
                if self.gb.nodes[n["id"]].get("kv_src"):
                    read.append(n["id"])
                elif not n["kv"]:
                    unknown.append(n["id"])
        lines = [l for l in self.d["links"] if l["kind"] in LINE_KINDS and not l["kv"] and not l.get("dc")]
        if read:
            self.add("Voltage", "info", "kv_from_text", f"The nominal voltage of {len(read)} station node(s) is not in the files. It was read "
                     "from names, descriptions, node codes or rated values.", (), read)
        if unknown or lines:
            self.add("Voltage", "warning", "kv_unknown", f"The voltage of {len(unknown)} station node(s) and {len(lines)} line(s) is neither in the "
                     "files nor in their texts. They are drawn in grey.", [l.get("aid") for l in lines], unknown)
        for l in self.d["links"]:
            if l["kind"] in LINE_KINDS and l["kv"] and not l.get("dc"):
                for k in (l["source"], l["target"]):
                    n = self.by_id[k]
                    if n["kind"] == "Station" and n["kv"] and not same_voltage(n["kv"], l["kv"]):
                        self.add("Voltage", "warning", "line_station_kv", f"'{l['name']}' ({l['kv']} kV) ends at {k} ({n['kv']} kV)",
                                 [l.get("aid")], [k])
        for l, before, after in self.gb.added["moved"]:
            self.add("Voltage", "warning", "line_other_level", f"'{l['name']}' ({l['kv'] or '?'} kV) ended at {before} in the data. "
                     f"It now ends at {after}, connected by a transformer.", [l.get("aid")], [before, after])

    def transformers(self):
        star = Counter()
        for l in self.d["links"]:
            if l["kind"] != "Transformer":
                continue
            a, b = self.by_id[l["source"]], self.by_id[l["target"]]
            if "Transformer 3W" in (a["kind"], b["kind"]):
                star[a["id"] if a["kind"] == "Transformer 3W" else b["id"]] += 1
            elif l.get("added"):
                self.add("Transformers", "warning", "added", f"{l['name']}: no transformer in the data between {a['id']} and {b['id']}",
                         [l.get("aid")], [a["id"], b["id"]])
            elif a["kv"] and a["kv"] == b["kv"]:
                self.add("Transformers", "warning", "same_kv", f"transformer '{l['name']}' connects two {a['kv']} kV nodes",
                         [l.get("aid")], [a["id"], b["id"]])
        for n in self.d["nodes"]:
            if n["kind"] == "Transformer 3W" and star[n["id"]] < 3:
                self.add("Transformers", "info", "3w_partial", f"3-winding transformer {n['id']}: {star[n['id']]} of 3 windings in the "
                         "displayed voltage range", nodes=[n["id"]])

    def multipod(self):
        drawn = defaultdict(list)
        for l in self.d["links"]:
            drawn[l["mRID"]].append(l.get("aid"))
        for m in self.d["multipods"]:
            for issue in m["issues"]:
                self.add("Multipod", "error" if "drawn" in issue and "not" not in issue else "warning", "multipod",
                         f"multipod '{m['name']}': {issue}", [a for x in m["legs"] for a in drawn[x["mRID"]]],
                         sorted({*m["junctions"], *m["stations"]}))

    def generation(self):
        for n in self.d["nodes"]:
            if n["kind"] in ("Generator", "Production unit", "Generating field") and n["deg"] == 0:
                self.add("Generation", "warning", "unconnected", f"{n['kind']} {n['id']} has no connection data in the sources",
                         [n["aid"]], [n["id"]])
        for l in self.d["links"]:
            if l["kind"] in ("Assignment", "Generating field") and any(w in l["how"] for w in _ASSIGNED):
                self.add("Generation", "info", "inferred_connection", f"{l['source']} → {l['target']}: {l['how']}",
                         [self.by_id[l["target"]]["aid"], self.by_id[l["source"]]["aid"]], [l["source"], l["target"]])

    def geography(self):
        for r in self.d["cgmes_report"]:
            if r[1] == "coordinate deviation":
                self.add("Geography", "warning", "coord_deviation", f"{r[5]}: {r[11]}", nodes=[r[5]])
        places, by_tso = defaultdict(list), defaultdict(list)
        for n in self.d["nodes"]:
            if n["kind"] == "Station" and n["lat"] is not None:
                places[round(n["lat"], 4), round(n["lon"], 4)].append(n)
                by_tso[n["tso"]].append(n)
        for ns in places.values():
            if len({n["station"] for n in ns}) > 1:
                self.add("Geography", "warning", "same_coordinates", "different stations with identical coordinates: "
                         + ", ".join(n["id"] for n in ns), nodes=[n["id"] for n in ns])
        at_sea, around = {n["id"] for n in self.d["nodes"] if (n["siting"] or {}).get("value") == "offshore"}, defaultdict(list)
        # what a platform is built for: an offshore wind farm or a DC connection, also of the platform beside it
        serving = {n["id"] for n in self.d["nodes"] if n["cat"] == "Generation" and n["id"] in at_sea or n["kind"] == "Converter"}
        for l in self.d["links"]:
            if l.get("dc"):
                serving |= {l["source"], l["target"]}
            if {l["source"], l["target"]} <= at_sea | serving:
                around[l["source"]].append(l["target"])
                around[l["target"]].append(l["source"])
        dry = [k for part in components(sorted(at_sea), around) if not serving & set(part) for k in part]
        if dry:
            self.add("Geography", "warning", "station_at_sea", f"{len(dry)} station(s) at sea without a wind farm or converter – coordinates plausible? "
                     + ", ".join(dry[:6]) + (" …" if len(dry) > 6 else ""), nodes=dry)
        for tso, ns in by_tso.items():
            if len(ns) < 5:
                continue
            centre = tuple(statistics.median(n[k] for n in ns) for k in ("lat", "lon"))
            far = [(km((n["lat"], n["lon"]), centre), n) for n in ns]
            limit = max(150, 3 * sorted(d for d, _ in far)[len(far) * 3 // 4])
            for d, n in far:
                if d > limit:
                    self.add("Geography", "warning", "outlier", f"{n['id']} lies {d:.0f} km from the centre of {tso} "
                             f"(limit {limit:.0f} km) – coordinates plausible?", nodes=[n["id"]])
        without = [n["id"] for n in self.d["nodes"] if n["kind"] == "Station" and n["lat"] is None]
        if without and self.d["geo"]:
            self.add("Geography", "info", "no_coordinates", f"{len(without)} station(s) without coordinates; their place is estimated: "
                     + ", ".join(without[:6]) + (" …" if len(without) > 6 else ""), nodes=without)

    def countries(self):
        for l in self.d["links"]:
            if l["kind"] != "Tie line" or l["how"] == DERIVED:
                continue
            a, b = self.by_id[l["source"]], self.by_id[l["target"]]
            if "?" in (a["tso"], b["tso"]):
                self.add("Countries", "warning", "tie_unknown_side", f"tie line '{l['name']}': neighbouring TSO unknown",
                         [l.get("aid")], [a["id"], b["id"]])
            elif a["tso"] == b["tso"] and a["kind"] == b["kind"] == "Station":
                self.add("Countries", "info", "tie_same_tso", f"tie line '{l['name']}' connects two stations of {a['tso']}",
                         [l.get("aid")], [a["id"], b["id"]])

    def sources(self):
        for l in self.d["links"]:
            for c in l.get("conflicts", []):
                self.add("Sources", "error", "conflict_" + c["attribute"].replace(" ", "_"),
                         f"'{l['name']}': {c['detail']} – OPC {c['opc']} / CGMES {c['cgmes']}", [l.get("aid")],
                         dict.fromkeys([l["source"], l["target"], *c["cgmes_nodes"]]))
        for r in self.d["cgmes_report"]:
            ends = [x for x in r[9].split(" – ") if x in self.by_id]
            if r[1] == "matched (mRID, other OPC type)":
                self.add("Sources", "info", "type_differs", f"'{r[5]}': {r[11]} (CGMES ends {r[10]})", nodes=ends)
            elif r[0] == "transformer" and r[1].startswith("CGMES station-internal"):
                self.add("Transformers", "warning", "transformer_inside", f"transformer '{r[6] or r[4]}' has both sides at one voltage level "
                         "of a station (e.g. a phase shifter) and is not on the map", nodes=[x for x in (r[10], r[9]) if x in self.by_id])
            elif r[1] == "OPC only":
                self.add("Sources", "warning", "opc_only", f"{r[7]} '{r[5]}' only in OPC: {r[11]}", nodes=ends)
            elif r[1] in ("not found in CGMES", "ambiguous"):
                self.add("Sources", "warning", "station_" + r[1].replace(" ", "_"), f"station {r[5]}: {r[1]}", nodes=[r[5]])
        for (status, tso, kind), n in sorted(Counter((r[1], r[2], r[0]) for r in self.d["cgmes_report"]).items()):
            if status.startswith("CGMES only") and self.gb.own:
                self.add("Sources", "info", "cgmes_only", f"{n} {kind}(s) of {tso} only in CGMES – added to the graph")
            elif status.startswith("below the displayed"):
                self.add("Sources", "info", "below_displayed", f"{n} {kind}(s) of {tso} lie below the displayed voltages")

    def model_dates(self):
        listed = _date(self.created)
        for m in self.gb.models:
            scenario = _date(m["scenario"])
            if listed and scenario and (days := abs((listed - scenario).days)) > 60:
                self.add("Model dates", "info", "date_gap", f"OPC list {listed.date()} vs CGMES {m['tso']} scenario {scenario.date()} "
                         f"({days} days): differences may be due to the model dates")

    def kpis(self):
        d, drawn = self.d, ("edge", "node + assignment", "station detail", "station")
        states = Counter(r[4] for r in d["report"])
        rows = Counter((r[0], r[1].split(" (")[0]) for r in d["cgmes_report"])
        status = Counter(a["matching"]["status"] or "OPC (no CGMES)" for a in d["assets"])
        severity = Counter(i["severity"] for i in self.issues)
        inferred = sum(any(w in l["how"] for w in _ASSIGNED) for l in d["links"]) + status["inferred"]
        return [
            ["Source elements", "OPC elements of the selected TSOs", len(self.gb.own)],
            ["Source elements", "OPC elements drawn (edge or node)", sum(states[s] for s in drawn)],
            ["Source elements", "OPC elements not drawn, with reason",
             sum(n for s, n in states.items() if s not in (*drawn, "node (no connection)"))],
            ["Source elements", "OPC elements drawn without connection", states["node (no connection)"]],
            *(["Source elements", f"CGMES {kind} – {state}", n] for (kind, state), n in sorted(rows.items())),
            ["Physical assets", "assets in the unified model", len(d["assets"])],
            *(["Physical assets", f"assets: {k}", n] for k, n in sorted(Counter(a["type"] for a in d["assets"]).items())),
            ["Physical assets", "substations", len(d["sites"])],
            ["Physical assets", "stations / voltage nodes", len(d["stations"])],
            *(["Physical assets", f"wind farms {where}", n] for where, n in sorted(Counter(
                x["siting"]["value"] for x in d["nodes"] if x["cat"] == "Generation" and x["siting"]).items())),
            ["Physical assets", "subsea cables", len({l["aid"] for l in d["links"] if l.get("subsea") and l["kind"] in ("Line", "Tie line") and l.get("aid")})],
            ["Physical assets", "transformers added automatically", len(self.gb.added["transformers"])],
            *(["Matching", f"assets matching status: {k}", n] for k, n in sorted(status.items())),
            ["Matching", "automatically derived connections", inferred],
            ["Matching", "unresolved conflicts OPC/CGMES", sum(len(l.get("conflicts", [])) for l in d["links"])],
            ["Graphic objects", "nodes", len(d["nodes"])], ["Graphic objects", "edges", len(d["links"])],
            *(["Quality", f"issues: {s}", severity[s]] for s in SEVERITIES)]
