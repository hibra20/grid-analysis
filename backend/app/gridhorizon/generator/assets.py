from __future__ import annotations

import hashlib
from collections import Counter, defaultdict

from .graph import LINE_KINDS
from .names import norm_key, same_id, same_voltage, section_keys

DERIVED = "tie line name (derived)"
EDGE_ASSETS = ("Line", "Tie line", "Transformer")
NODE_KINDS = ("Station", "Foreign", "Multipod node", "Border node", "Transformer 3W")
_MEASURED = ("length_km", "r", "x", "eic", "ratedU", "ratedS", "windings", "segments")


def hid(prefix, *parts):
    return prefix + "-" + hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:10]


def attr(value, source):
    return {"value": value, "source": source}


def multipods(gb):
    by_id = {e["id"]: e for e in gb.all}
    legs = defaultdict(list)
    for child, parent in gb.list.parent_of.items():
        if child in by_id and by_id[child]["tso"] in gb.sel:
            legs[parent].append(child)
    for r in gb.report_rows:
        if r[4].startswith("aggregate of sections") and r[0] in by_id:
            for key in section_keys(by_id[r[0]]["spec"]):
                for x in gb.section_owner.get(key, []):
                    if x["id"] != r[0] and x["id"] not in legs[r[0]]:
                        legs[r[0]].append(x["id"])
    drawn, at = defaultdict(list), defaultdict(list)
    for l in gb.links:
        if l["kind"] in LINE_KINDS and l["how"] != DERIVED:
            drawn[l["mRID"]].append(l)
            for n in (l["source"], l["target"]):
                if gb.nodes[n]["kind"] == "Multipod node":
                    at[n].append(l)
    for parent, children in legs.items():
        joints = {n for c in children for l in drawn.get(c, []) for n in (l["source"], l["target"])
                  if gb.nodes[n]["kind"] == "Multipod node"}
        for joint in joints:
            for l in at[joint]:
                if l["mRID"] in by_id and l["mRID"] not in children \
                        and gb.list.parent_of.get(l["mRID"], parent) == parent:
                    children.append(l["mRID"])
    found = []
    for parent, children in sorted(legs.items()):
        shown, issues, ends, joints, stations = [], [], Counter(), set(), set()
        for c in sorted(children):
            ls, name = drawn.get(c, []), by_id[c]["name"]
            shown.append({"mRID": c, "name": name, "drawn": len(ls), "ends": [[l["source"], l["target"]] for l in ls]})
            if len(ls) != 1:
                issues.append(f"leg '{name}' " + ("not drawn" if not ls else f"drawn {len(ls)} times"))
            for l in ls[:1]:
                ends.update((l["source"], l["target"]))
        for n, count in ends.items():
            (joints if gb.nodes[n]["kind"] == "Multipod node" or count == len(children) >= 3 else stations).add(n)
        if drawn.get(parent):
            issues.append("parent drawn as an edge (would duplicate its legs)")
        if len(children) >= 3 and len(joints) != 1 and all(x["drawn"] == 1 for x in shown):
            issues.append(f"{len(children)} legs but {len(joints)} common junction(s)")
        found.append({"parent": parent, "name": by_id.get(parent, {}).get("name", "(parent not in the list)"),
                      "legs": shown, "junctions": sorted(joints), "stations": sorted(stations),
                      "status": "issue" if issues else "ok", "issues": issues})
    return found


def build(gb, data):
    """One record per physical asset and station; every value says where it comes from."""
    assets, stations, sites, listed = {}, {}, {}, {e["id"]: e for e in gb.all}
    codes = dict(gb.list.codes)  # those of the map an export was made from; each is given once
    subs, kv_src = {}, {k: n["kv_src"] for k, n in gb.nodes.items() if n.get("kv_src")}
    for e in gb.all:
        if e["type"] == "SUB":
            subs.setdefault((e["name"], int(e["kv"]) if e["kv"] else None), e["id"])
    by_id, groups = {n["id"]: n for n in data["nodes"]}, defaultdict(list)
    for i, l in enumerate(data["links"]):
        l["gid"] = f"E{i}"
        if l["kind"] in EDGE_ASSETS and l["how"] != DERIVED and not l.get("same_asset"):
            groups["Transformer" if l["kind"] == "Transformer" else "Line", l["mRID"] or l["name"]].append(l)
    for (kind, key), ls in groups.items():
        l = ls[0]
        cg, e = l.get("cg") or {}, listed.get(l["mRID"])
        aid = (e or {}).get("code") or hid("A", kind, same_id(key) if l["mRID"] else key)
        ends = sorted({x["source"] for x in ls} | {x["target"] for x in ls})
        a = assets[aid] = {
            "id": aid, "type": l["kind"], "tso": l["tso"], "source": l.get("src", "OPC"), "sources": {}, "attributes": {},
            "matching": dict(l.get("match") or {"method": "OPC", "status": "OPC" if e else ""}),
            "conflicts": l.get("conflicts", []), "graphic": [x["gid"] for x in ls], "nodes": ends}
        if e:
            a["sources"]["opc"] = {"mRID": e["id"], "name": e["name"], "spec": e["spec"], "element_type": e["type"], "tso": e["tso"]}
            both = cg.get("kv") and same_voltage(cg["kv"], e["kv"], 0.0800001)
            a["attributes"].update(
                name=attr(e["name"], "OPC"), voltage_kV=attr(e["kv"], "OPC + CGMES" if both else "OPC"),
                end_points=attr([l["source"], l["target"]] if len(ls) == 1 else ends, f"OPC ({l['how']})"),
                lifetime=attr([e["start"], e["end"]], "OPC"))
        if cg:
            a["sources"]["cgmes"] = {"mRID": cg.get("ids", []), "name": cg.get("name", ""), "terminals": cg.get("terminals", [])}
            if cg.get("ends"):
                a["attributes"]["end_points_cgmes"] = attr(cg["ends"], "CGMES (terminals)")
        if not e:
            where = "CGMES" if cg else l["how"]
            a["attributes"].update(name=attr(cg.get("name") or l["name"], where), voltage_kV=attr(l["kv"], cg.get("kv_src", where)),
                                   end_points=attr(ends, "CGMES (terminals)" if cg else where))
        if l.get("added"):
            a["attributes"]["note"] = attr("Added automatically. Rated values are unknown.", l["how"])
        for k, v in (l.get("cgmes") or {}).items():
            if k in _MEASURED:
                a["attributes"][k] = attr(v, "CGMES")
        wet = [x["subsea"] for x in ls if x.get("subsea")]
        if wet:
            a["attributes"]["conductor"] = attr("subsea cable", wet[0]["source"])
            if lengths := [w["km"] for w in wet if w["km"]]:
                a["attributes"]["subsea_km"] = attr(round(sum(lengths), 1), wet[0]["source"])
        for x in ls:
            x["aid"] = aid
    for n in data["nodes"]:
        if n["kind"] in NODE_KINDS:
            sid = n["aid"] = codes.pop(("S", norm_key(n["station"]), n["kv"]), None) or hid("S", n["id"])
            source = n.get("src", "OPC")
            stations[sid] = {
                "id": sid, "name": n["id"], "kind": n["kind"], "tso": n["tso"], "source": source, "virtual": n.get("virtual"),
                "mrid_opc": subs.get((n["station"], n["kv"])) or subs.get((n["station"], None)) or "",
                "mrid_cgmes": n.get("station_id") or "", "site": "",
                "attributes": {"voltage_kV": attr(n["kv"], kv_src.get(n["id"]) or ("CGMES" if source.startswith("CGMES") else "OPC")),
                               **({"siting": attr(**n["siting"])} if n.get("siting") else {}),
                               "coordinates": attr([n["lat"], n["lon"]] if n.get("lat") is not None else None,
                                                   n.get("coord_src") or "")}}
            if n["kind"] in ("Station", "Foreign"):
                site = sites.setdefault((n["station"], n["tso"]), {
                    "id": (n["station"], n["tso"]) not in sites and codes.pop(("U", norm_key(n["station"])), None) or hid("U", n["station"], n["tso"]), "name": n["station"], "tso": n["tso"], "voltages": [],
                    "stations": [], "mrid_cgmes": "", "mrid_opc": ""})
                site["voltages"].append(n["kv"])
                site["stations"].append(n["id"])
                site["mrid_cgmes"] = site["mrid_cgmes"] or n.get("station_id") or ""
                site["mrid_opc"] = site["mrid_opc"] or stations[sid]["mrid_opc"]
                n["site"] = stations[sid]["site"] = site["id"]
            continue
        e, source = listed.get(n.get("uid") or ""), n.get("src")
        aid = (e or {}).get("code") or hid("A", n["kind"], same_id(n["uid"]) if n.get("uid") else n["id"])
        n["aid"] = aid
        state = {"OPC + CGMES": ("mRID", "verified"), "CGMES only": ("CGMES", "CGMES only")}.get(source, ("OPC", "OPC"))
        a = assets[aid] = {
            "id": aid, "type": n["kind"], "tso": n["tso"], "source": source or "OPC", "sources": {},
            "attributes": {"name": attr(e["name"] if e else n["id"], "OPC" if e else "CGMES")},
            "matching": {"method": state[0], "status": state[1]}, "conflicts": [], "graphic": [n["id"]], "nodes": [n["id"]]}
        if e:
            a["sources"]["opc"] = {"mRID": e["id"], "name": e["name"], "spec": e["spec"], "element_type": e["type"], "tso": e["tso"]}
            a["attributes"]["voltage_kV"] = attr(e["kv"], "OPC")
        if n.get("cgmes"):
            a["sources"]["cgmes"] = {**n["cgmes"], "mRID": n.get("uid") or ""}
            a["attributes"].update({k: attr(v, "CGMES") for k, v in n["cgmes"].items()})
        if n.get("siting"):
            a["attributes"]["siting"] = attr(**n["siting"])
    for a in assets.values():
        for k, v in listed.get(a["sources"].get("opc", {}).get("mRID"), {}).get("values", {}).items():
            a["attributes"].setdefault(k, attr(v, "OPC"))
    satellites = {n["uid"]: n["aid"] for n in data["nodes"] if n.get("uid") and n["aid"] in assets}
    for l in data["links"]:
        a = assets.get(satellites.get(l.get("same_asset"), ""))
        if not a:
            continue
        l["aid"], cg = a["id"], l.get("cg") or {}
        a["graphic"].append(l["gid"])
        a["nodes"] = sorted({*a["nodes"], l["source"], l["target"]})
        a["sources"]["cgmes"] = {"mRID": cg.get("ids", []), "name": cg.get("name", ""),
                                 "terminals": cg.get("terminals", []), "type": "ACLineSegment"}
        a["attributes"]["end_points_cgmes"] = attr([l["source"], l["target"]], "CGMES (terminals)")
        a["attributes"].update({k: attr(v, "CGMES") for k, v in (l.get("cgmes") or {}).items()
                                if k in ("length_km", "r", "x", "segments")})
        a["matching"], a["source"] = {"method": "mRID", "status": "type differs"}, "OPC + CGMES"
    for l in data["links"]:
        if l["kind"] not in ("Assignment", "Busbar", "Generating field"):
            continue
        for k, other in ((l["source"], l["target"]), (l["target"], l["source"])):
            a = assets.get(by_id[k]["aid"])
            if a and "connected_to" not in a["attributes"]:
                a["attributes"]["connected_to"], l["aid"] = attr(other, l["how"]), a["id"]
                if not (a["attributes"].get("voltage_kV") or {}).get("value"):
                    a["attributes"]["voltage_kV"] = attr(l["kv"] or by_id[other]["kv"], l["how"])
                break
    return list(assets.values()), list(stations.values()), list(sites.values())
