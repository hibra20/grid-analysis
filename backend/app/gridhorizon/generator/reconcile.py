from __future__ import annotations

import math
import re
from bisect import bisect_left
from collections import Counter, defaultdict
from functools import lru_cache

from ..progress import log
from .cgmes_network import Network, Tables, models
from .names import CATEGORY, chosen_voltage, km, norm_key, same_id, same_voltage, voltage_class

HEADER = ["check", "status", "TSO", "mRID (OPC)", "mRID (CGMES)", "name (OPC)", "name (CGMES)", "type", "kV",
          "end points (OPC)", "end points (CGMES)", "detail"]

FROM_TEXT = "CGMES (read from texts or rated values)"


def kv_ok(a, b):
    return same_voltage(a, b, 0.0800001)


@lru_cache(maxsize=100_000)
def clean(name):
    return norm_key(re.sub(r"\d+", "", name or ""))


class _Similar:
    """The CGMES stations that can score at all for a station of the list: near it or with a similar name."""

    def __init__(self, stations, names):
        by_kv = defaultdict(list)
        for key in stations:
            by_kv[key[1]].append(key)
        self.levels, self.by_name, self.by_lat = by_kv, defaultdict(set), defaultdict(set)
        self.place = {key: i for i, key in enumerate(key for keys in by_kv.values() for key in keys)}
        for key, s in stations.items():
            for name in names[key]:
                self.by_name[name].add(key)
            if s["xy"]:
                self.by_lat[math.floor(s["xy"][0] * 10)].add(key)
        self.sorted = sorted(self.by_name)

    def to(self, n):
        own, found = clean(n["station"]), set()
        if own:
            found.update(*(self.by_name.get(own[:i], ()) for i in range(1, len(own) + 1)))
            at = bisect_left(self.sorted, own)
            while at < len(self.sorted) and self.sorted[at].startswith(own):
                found |= self.by_name[self.sorted[at]]
                at += 1
        if "lat" in n:
            row = math.floor(n["lat"] * 10)
            found.update(*(self.by_lat.get(row + i, ()) for i in (-1, 0, 1)))
        return sorted((key for key in found if kv_ok(key[1], n["kv"])), key=self.place.__getitem__)


def display_names(objects):
    """What a station is called: its description if only one station has it, else its name, else name and id."""
    def tidy(text):
        text = re.sub(r"\s*\d+(\.\d+)?\s*kV$", "", (text or "").strip(), flags=re.I)
        return text.title() if text.isupper() else text
    subs = {i: d for i, d in objects.items() if d["_cls"] == "Substation"}
    about = {i: tidy(d.get("IdentifiedObject.description")) for i, d in subs.items()}
    named = {i: tidy(d.get("IdentifiedObject.name")) or i[:8] for i, d in subs.items()}
    described, plain = Counter(map(norm_key, about.values())), Counter(map(norm_key, named.values()))
    chosen = {i: about[i] if about[i] and described[norm_key(about[i])] == 1 else named[i] for i in subs}
    total = Counter(map(norm_key, chosen.values()))
    start = Counter(norm_key(f"{name} ({i[:8]})") for i, name in chosen.items())
    return {i: name if total[norm_key(name)] == 1 or plain[norm_key(name)] == 1 and name == named[i]
            else f"{name} ({i[:8] if start[norm_key(f"{name} ({i[:8]})")] == 1 else i})" for i, name in chosen.items()}


class Reconciler:
    def __init__(self, data, min_kv=None, injections="all", transformer_min_kv=None, wgs84=True, levels=None):
        border = [f.name for f in data.files if {"EQ_BD", "TP_BD"} & set(f.profiles)]
        tables = Tables(data.objects, wgs84, border)
        self.nets = [Network(m, tables) for m in models(data)]
        self.min_kv_wanted, self.injections, self.transformer_wanted = min_kv, injections, transformer_min_kv
        self.levels = levels
        self.o, self.places = data.objects, tables.places

    def __call__(self, gb):
        self.gb, self.rows, self.boundary, self.shared = gb, gb.cgmes_rows, {}, set()
        self.names = display_names(self.o)
        by_id = {same_id(e["id"]): e["tso"] for e in gb.all}
        for net in self.nets:
            votes = Counter(by_id[k] for i in net.m.own if (k := same_id(i)) in by_id)
            if votes:
                tso, how = votes.most_common(1)[0][0], f"mRID overlap with OPC {dict(votes.most_common(3))}"
            else:
                tso, how = net.m.label, "from CGMES header/file name (no OPC overlap)"
            gb.cgmes_info.append(f"CGMES {net.m.name}: TSO {tso} ({how}); {net.summary()}")
            gb.available.add(tso)
            if gb.wanted is None or tso.upper() in gb.wanted:
                gb.sel.add(tso)
                log(f"{net.m.name.rsplit(' › ', 1)[-1]}: operator {tso}, {len(net.stations):,} voltage levels, {len(net.branches):,} lines, {len(net.transformers):,} transformers")
                self.run(net, tso)
            else:
                gb.unused.append((net.m.name, tso))
        gb.shared_border = len(self.shared)
        return gb

    def run(self, net, tso):
        gb = self.gb
        own = [e["kv"] for e in gb.own if e["tso"] == tso and e["kv"] and e["type"] in ("LINE", "TIE")]
        count = Counter(key[1] for key in net.stations if key[1])
        if self.levels:
            self.min_kv = min(self.levels) * 0.92
        elif self.min_kv_wanted:
            self.min_kv = float(self.min_kv_wanted)
        elif own:
            self.min_kv = min(own) * 0.92
        else:
            often = sorted((v for v, c in count.items() if c >= 3), reverse=True)
            self.min_kv = often[min(1, len(often) - 1)] * 0.92 if often else 0
        lower = sorted((v for v, c in count.items() if v < self.min_kv and c >= 3), reverse=True)
        self.transformer_min = (float(self.transformer_wanted) if self.transformer_wanted
                                else lower[0] if lower else self.min_kv) * 0.99
        gb.cgmes_info.append(f"{tso}: voltages {self.displayed()}, transformer sides from {self.transformer_min:.0f} kV")
        self.net, self.tso, self.joints = net, tso, {}
        gb.models.append({"tso": tso, "name": net.m.name, "scenario": net.m.scenario})
        self.segments = defaultdict(list)
        for b in net.branches:
            for i in b["ids"] + ([b["line"]] if b["line_name"] else []):
                self.segments[same_id(i)].append(b)
        self.by_id = {same_id(t["id"]): t for t in net.transformers}
        self.map_stations()
        self.listed = {same_id(e["id"]): e for e in gb.all}
        used = set()
        self.match_lines(used)
        self.match_transformers(used)
        if gb.own:
            log(f"{len(used):,} connections found both in CGMES and in the equipment list")
        self.add_lines(used)
        self.add_transformers(used)
        self.add_injections()
        self.check_coordinates()
        for i, name, cls, kv, why in net.not_drawn:
            self.row("not drawn", "not connected (not drawn)", "", i, "", name, cls, kv, "", "", why)

    def map_stations(self):
        net, stations, gb = self.net, self.net.stations, self.gb
        names = {}
        for key, s in stations.items():
            texts = [s["name"], s["desc"], *(net.name(v) for v in s["vls"])]
            names[key] = {clean(t) for t in texts if clean(t)}
        votes = defaultdict(Counter)
        for l in gb.links:
            for b in self.segments.get(same_id(l["mRID"]), [])[:1]:
                ends = [e[1:] for e in b["ends"] if e[0] == "station"]
                if len(ends) != 2:
                    continue
                s, t = l["source"], l["target"]
                if self._sim(s, ends[1], names) + self._sim(t, ends[0], names) > \
                        self._sim(s, ends[0], names) + self._sim(t, ends[1], names):
                    ends.reverse()
                votes[s][ends[0]] += 2
                votes[t][ends[1]] += 2
        similar = _Similar(stations, names)
        self.map, self.rev = {}, defaultdict(list)
        for k, n in gb.nodes.items():
            # a station the list only knows as a neighbour is one of this model when the model has it by that name
            foreign = n["tso"] == "?" or n["kind"] == "Foreign" and n["tso"] == self.tso
            if not (foreign or n["kind"] == "Station" and n["tso"] == self.tso) or not n["kv"]:
                continue
            candidates = dict.fromkeys([*votes[k], *similar.to(n)])
            best, score = None, 0
            for key in candidates:
                if kv_ok(key[1], n["kv"]) and (found := votes[k][key] + self._sim(k, key, names)) > score:
                    best, score = key, found
            matched = best is not None and score >= 2.5
            if foreign and not matched:
                continue
            if foreign:
                n.update(kind="Station", tso=self.tso, cat=voltage_class(n["kv"]))
            detail = f"score {score:.1f}"
            if matched:
                self.map[k] = best
                self.rev[best].append(k)
                n.setdefault("station_id", None)
                n["station_id"] = n["station_id"] or best[0]
                n["src"] = "OPC + CGMES"
                if "lat" in n and stations[best]["xy"]:
                    detail += f", distance {km((n['lat'], n['lon']), stations[best]['xy']):.1f} km"
            self.row("station", "matched" if matched else "not found in CGMES", "", best[0] if matched else "", k,
                     self.disp(best) if matched else "", "Station", n["kv"], "", "", detail)
        self.listed_as = {}
        for k, key in self.map.items():
            self.listed_as.setdefault(key[0], gb.nodes[k]["station"])
        alias = defaultdict(Counter)
        for k, key in self.map.items():
            alias[key[1]][gb.nodes[k]["kv"]] += 1
        self.kv_alias = {kv: c.most_common(1)[0][0] for kv, c in alias.items()}
        for key, ks in self.rev.items():
            if len(ks) > 1:
                self.row("station", "ambiguous", "", key[0], ", ".join(ks), self.disp(key), "Station", key[1], "", "",
                         "several OPC stations mapped to one CGMES station")

    def _sim(self, k, key, names):
        n, s, score = self.gb.nodes[k], self.net.stations[key], 0
        if "lat" in n and s["xy"]:
            distance = km((n["lat"], n["lon"]), s["xy"])
            score += 3 if distance < 1 else 2 if distance < 3 else 1 if distance < 6 else 0
        own, known = clean(n["station"]), names.get(key, set())
        if own in known:
            score += 3
        elif own and any(len(x) >= 4 and (own.startswith(x) or x.startswith(own)) for x in known):
            score += 1.5
        return score

    def disp(self, key):
        return self.names.get(key[0]) or self.net.stations[key]["name"]

    def node_for(self, end, hint=""):
        gb = self.gb
        if end[0] == "station":
            key = end[1:]
            if self.rev.get(key):
                return self.rev[key][0]
            s = self.net.stations[key]
            k = gb.node(self.listed_as.get(key[0]) or self.disp(key), self.kv_alias.get(key[1], key[1]), self.tso, station_id=key[0])
            n = gb.nodes[k]
            n.setdefault("src", "CGMES")
            if s["learned"]:
                n["kv_src"] = FROM_TEXT
            if s["xy"] and "lat" not in n:
                (n["lat"], n["lon"]), n["coord_src"] = s["xy"], s["xy_src"]
            self.rev[key].append(k)
            return k
        if end[0] == "junction":
            if end[1] not in self.joints:
                self.joints[end[1]] = gb.node(f"Multipod node {hint}", None, self.tso, "Multipod node", "Multipod node", end[1])
            return self.joints[end[1]]
        if end[1] not in self.boundary:
            name = self.o.get(end[1], {}).get("IdentifiedObject.name") or hint
            self.boundary[end[1]] = gb.node(f"X-node {name}", None, "X", "Border node", "Border node", end[1]), self.net
        elif self.boundary[end[1]][1] is not self.net:
            self.shared.add(end[1])
        return self.boundary[end[1]][0]

    def ends_text(self, b):
        return " – ".join(self.disp(e[1:]) if e[0] == "station" else e[0] for e in b["ends"])

    def wants(self, kv):
        return bool(kv) and kv >= self.min_kv and chosen_voltage(kv, self.levels)

    def displayed(self):
        return ", ".join(f"{v:g}" for v in sorted(self.levels, reverse=True)) + " kV" if self.levels else f"from {self.min_kv:.0f} kV"

    def shown(self, b):
        return bool(b.get("dc") or self.wants(b["kv"]) if b["kv"] else self.levels or not self.min_kv_wanted)

    def match_lines(self, used):
        """Equal ids first, for all lines; only what is left may be matched by its ends."""
        free, border = defaultdict(list), defaultdict(list)
        for b in self.net.branches:
            if not self.shown(b):
                continue
            free[tuple(sorted(str(e[1:]) for e in b["ends"]))].append(b)
            if any(e[0] == "boundary" for e in b["ends"]):
                for e in b["ends"]:
                    if e[0] == "station":
                        border[e[1:]].append(b)
        rest = []
        for l in self.gb.links:
            ms, mt = self.map.get(l["source"]), self.map.get(l["target"])
            if l["kind"] not in ("Line", "Tie line") or l.get("src") \
                    or l["tso"] != self.tso and not (l["kind"] == "Tie line" and (ms or mt)):
                continue
            b = next((x for x in self.segments.get(same_id(l["mRID"]), []) if id(x) not in used), None)
            if b is None:
                rest.append((l, ms, mt))
            else:
                self._matched(l, b, "mRID", ms, mt, used)
        for l, ms, mt in rest:
            b, how, among = None, "", []
            if ms and mt:
                among, how = free.get(tuple(sorted((str(ms), str(mt)))), []), "end points"
            if l["kind"] == "Tie line" and bool(ms) != bool(mt):
                among, how = border.get(ms or mt, []), "station + boundary"
            among = [x for x in among if id(x) not in used and (not l["kv"] or not x["kv"] or kv_ok(x["kv"], l["kv"]))]
            if among:
                b = max(among, key=lambda x: self._name_sim(l["name"], x))
                if len(among) > 1:
                    how += ", parallel circuits: pairing by name only"
                self._matched(l, b, how, ms, mt, used)
                continue
            l["src"], l["match"] = "OPC only", {"method": "", "status": "OPC only"}
            self.row("line", "OPC only", l["mRID"], "", l["name"], "", l["kind"], l["kv"], f"{l['source']} – {l['target']}", "",
                     "no CGMES branch with this mRID or between the mapped stations" if ms and mt
                     else "end station(s) not found in CGMES")

    def _matched(self, l, b, how, ms, mt, used):
        used.add(id(b))
        l["src"], l["cgmes"], l["cg"] = "OPC + CGMES", self.attributes(b), self.evidence(b)
        ends, listed, detail = {e[1:] for e in b["ends"] if e[0] == "station"}, f"{l['source']} – {l['target']}", []
        if how == "mRID" and ms and mt and len(ends) == 2 and {ms, mt} != ends:
            detail.append(("end points", "end points differ"))
        if l["kv"] and b["kv"] and not kv_ok(l["kv"], b["kv"]):
            detail.append(("voltage", f"voltage OPC {l['kv']} kV / CGMES {b['kv']:.0f} kV"))
        if detail:
            l["src"] = "mismatch"
            l["conflicts"] = l.get("conflicts", []) + [
                {"attribute": what, "detail": text, "opc": listed, "cgmes": self.ends_text(b),
                 "cgmes_nodes": l["cg"]["end_nodes"]} for what, text in detail]
        l["match"] = {"method": how, "status": "conflict" if detail else "verified" if how == "mRID" else "inferred"}
        self.row("line", "mismatch" if detail else f"matched ({how})", l["mRID"], ",".join(b["ids"][:3]), l["name"],
                 b["line_name"] or b["name"], l["kind"], l["kv"], listed, self.ends_text(b), "; ".join(t for _, t in detail))

    @staticmethod
    def _name_sim(name, b):
        def words(text):
            return set(re.findall(r"[a-z]+|\d+", text.lower()))
        return len(words(name) & words(b["line_name"] or b["name"]))

    def evidence(self, b):
        nodes = [self.rev[e[1:]][0] if e[0] == "station" and self.rev.get(e[1:]) else None for e in b["ends"]]
        return {"ids": b["ids"], "line": b.get("line") or "", "name": b["line_name"] or b["name"], "kv": b["kv"],
                "kv_src": FROM_TEXT if b.get("learned") else "CGMES",
                "terminals": [{"terminal": t, "node": c} for t, c in b.get("terms", [])], "via": len(b.get("via", [])),
                "ends": [self.disp(e[1:]) if e[0] == "station" else e[0] for e in b["ends"]], "end_nodes": nodes}

    @staticmethod
    def attributes(b):
        found = {"length_km": round(b["length"], 2) if b["length"] is not None else None, "r": b["r"], "x": b["x"],
                 "segments": len(b["ids"]), "eic": b["eic"], "cgmes_name": b["line_name"] or b["name"]}
        return {k: v for k, v in found.items() if v not in (None, "")}

    def sides(self, t):
        sides = [s for s in t["sides"] if s[0][0] == "station" and s[0][2] and s[0][2] >= self.transformer_min]
        return sides if any(self.wants(s[0][2]) for s in sides) else []

    def _transformer(self, t):
        """(evidence, attributes)"""
        return ({"ids": [t["id"]], "name": t["name"], "windings": len(t["sides"]),
                 "terminals": [{"terminal": s[3], "node": s[4]} for s in t["sides"]]},
                {"cgmes_name": t["name"], "ratedU": "/".join(f"{s[1]:g}" for s in t["sides"] if s[1]),
                 "ratedS": max((s[2] or 0) for s in t["sides"]) or None, "windings": len(t["sides"])})

    def _sides_text(self, t):
        return " / ".join(f"{self.disp(s[0][1:])} {s[0][2]:g}" for s in self.sides(t))

    def match_transformers(self, used):
        rest = []

        def matched(l, t, how):
            used.add(id(t))
            l["src"], l["match"] = "OPC + CGMES", {"method": how, "status": "verified" if how == "mRID" else "inferred"}
            l["cg"], l["cgmes"] = self._transformer(t)
            self.row("transformer", f"matched ({how})", l["mRID"], t["id"], l["name"], t["name"], "Transformer", l["kv"],
                     f"{l['source']} – {l['target']}", self._sides_text(t), "")
        for l in self.gb.links:
            if l["kind"] != "Transformer" or l["tso"] != self.tso or l.get("src"):
                continue
            t = self.by_id.get(same_id(l["mRID"]))
            if t is not None and id(t) not in used:
                matched(l, t, "mRID")
            else:
                rest.append(l)
        for l in rest:
            ms, mt = self.map.get(l["source"]), self.map.get(l["target"])
            among = [t for t in self.net.transformers if id(t) not in used and ms and mt
                     and {ms, mt} <= {s[0][1:] for s in t["sides"] if s[0][0] == "station"}]
            if among:
                matched(l, max(among, key=lambda t: self._name_sim(l["name"], {"line_name": t["name"], "name": ""})), "end points")
                continue
            l["src"], l["match"] = "OPC only", {"method": "", "status": "OPC only"}
            self.row("transformer", "OPC only", l["mRID"], "", l["name"], "", "Transformer", l["kv"],
                     f"{l['source']} – {l['target']}", "", "")

    def link(self, source, target, name, kind, kv, identifier, extra, evidence, **more):
        self.gb.links.append({
            "source": source, "target": target, "name": name, "kind": kind, "kv": int(round(kv)) if kv else None,
            "spec": "", "mRID": identifier, "tso": self.tso, "start": "", "end": "", "how": "CGMES", "src": "CGMES only",
            "cgmes": extra, "match": {"method": "CGMES", "status": "CGMES only"}, "cg": evidence, **more})

    def add_lines(self, used):
        gb = self.gb
        for b in self.net.branches:
            if id(b) in used:
                continue
            name, ids = b["line_name"] or b["name"], ",".join(b["ids"][:3])

            def row(status, kind, opc="", listed="", drawn="", detail=""):
                self.row("line", status, opc, ids, listed, name, kind, b["kv"], drawn, self.ends_text(b), detail)
            if not self.shown(b):
                row("below the displayed voltages (not drawn)", "Line", detail=f"displayed {self.displayed()}"
                    if b["kv"] else "voltage unknown")
                continue
            low = [e for e in b["ends"] if e[0] == "station" and not self.wants(e[2])]
            if low and b["kv"] and not b.get("dc") and not any(e[0] == "station" and e[2] and kv_ok(e[2], b["kv"]) for e in b["ends"]):
                row("below the displayed voltages (not drawn)", "Line", detail="an end is below the displayed voltages")
                continue
            same = next((self.listed[k] for i in b["ids"] + ([b["line"]] if b["line_name"] else [])
                         if (k := same_id(i)) in self.listed), None)
            known = [self.rev[e[1:]][0] for e in b["ends"] if e[0] == "station" and self.rev.get(e[1:])]
            if same is not None and len(set(known)) == 2:
                s, t = (self.node_for(e, name) for e in b["ends"])
                self.link(s, t, name, "Line", b["kv"], b["ids"][0], self.attributes(b), self.evidence(b),
                          same_asset=same["id"])
                gb.links[-1].update(src="OPC + CGMES", match={"method": "mRID", "status": "type differs"})
                row("matched (mRID, other OPC type)", "Line", same["id"], same["name"],
                    detail=f"CGMES {b['cls']} = OPC {same['type']}; connection between two OPC stations drawn from CGMES, same asset")
                continue
            if same is not None:
                n = next((k for k, v in gb.nodes.items() if v["uid"] == same["id"]), None)
                if n and not gb.nodes[n].get("cgmes"):
                    gb.nodes[n]["cgmes"] = {**self.attributes(b), "cgmes_ends": self.ends_text(b)}
                    if not gb.nodes[n]["kv"] and b["kv"]:
                        gb.nodes[n]["kv"] = int(round(b["kv"]))
                row("matched (mRID, other OPC type)", "Line", same["id"], same["name"], n or "",
                    f"CGMES {b['cls']} = OPC {same['type']}; drawn once as OPC element")
                continue
            s, t = (self.node_for(e, name) for e in b["ends"])
            if s == t:
                row("CGMES station-internal (not drawn)", "Line", detail="both ends in the same station/voltage")
                continue
            kind = "Tie line" if any(e[0] == "boundary" for e in b["ends"]) else "Line"
            self.link(s, t, name, kind, b["kv"], min(b["ids"]), self.attributes(b), self.evidence(b),
                      **({"dc": True} if b.get("dc") else {}))
            row("CGMES only (added)", kind, detail="not in OPC list")

    def add_transformers(self, used):
        for t in self.net.transformers:
            if id(t) in used:
                continue
            sides, kind = self.sides(t), f"Transformer {len(t['sides'])}W"
            if len({s[0] for s in sides}) < 2:
                inside = len(sides) > 1
                self.row("transformer", "CGMES station-internal (not drawn)" if inside else "below the displayed voltages (not drawn)",
                         "", t["id"], "", t["name"], kind,
                         max((s[0][2] or 0 for s in t["sides"] if s[0][0] == "station"), default=None), "",
                         self.node_for(sides[0][0]) if inside else "",
                         "both sides at one voltage level, e.g. a phase shifter" if inside else "fewer than two sides at displayed voltages")
                continue
            nodes, (evidence, extra) = [self.node_for(s[0]) for s in sides], self._transformer(t)
            if len(nodes) == 2:
                self.link(nodes[0], nodes[1], t["name"], "Transformer", max(s[0][2] for s in sides), t["id"], extra, evidence)
            else:
                star = self.gb.node(f"{t['name']} (3W)", None, self.tso, "Transformer 3W", "Transformer", t["id"])
                self.gb.nodes[star]["src"] = "CGMES"
                for n, s in zip(nodes, sides):
                    self.link(star, n, t["name"], "Transformer", s[0][2], t["id"], extra, evidence)
            self.row("transformer", "CGMES only (added)", "", t["id"], "", t["name"], kind, sides[0][0][2], "",
                     self._sides_text(t), "not in OPC list")

    def add_injections(self):
        if self.injections == "none":
            return
        gb = self.gb
        drawn = {same_id(n["uid"]): k for k, n in gb.nodes.items() if n["uid"]}
        for x in self.net.injections:
            e = x["end"]
            if self.injections == "gen" and x["kind"] in CATEGORY:
                continue
            if e[0] != "station" or not self.wants(e[2]):
                self.row("injection", "below the displayed voltages (not drawn)", "", x["id"], "", x["name"], x["kind"],
                         e[2] if e[0] == "station" else None, "", "", "")
                continue
            info = {k: v for k, v in {"cgmes_class": x["cls"], "ratedS_MVA": x["ratedS"], "maxP_MW": x["maxP"],
                                      "p_MW": x["p"]}.items() if v not in (None, "")}
            if same_id(x["id"]) in drawn:
                n = gb.nodes[drawn[same_id(x["id"])]]
                n.update(symbol=x["kind"], src="OPC + CGMES", cgmes=info)
                self.row("injection", "matched (mRID)", x["id"], x["id"], n["name"], x["name"], x["kind"], e[2], "",
                         self.disp(e[1:]), "")
                continue
            station = self.node_for(e)
            evidence = {"ids": [x["id"]], "name": x["name"], "terminals": [{"terminal": a, "node": b} for a, b in x["terms"]]}
            k = gb.node(f"{x['name']} [{x['kind']}]", None, self.tso, x["kind"], CATEGORY.get(x["kind"], "Generation"), x["id"])
            gb.nodes[k].update(symbol=x["kind"], src="CGMES only", cgmes=info)
            self.link(k, station, x["name"], "Assignment", e[2], x["id"], info, evidence)
            self.row("injection", "CGMES only (added)", "", x["id"], "", x["name"], x["kind"], e[2], "", self.disp(e[1:]), "")

    def check_coordinates(self):
        for k, key in self.map.items():
            n, s = self.gb.nodes[k], self.net.stations[key]
            if not s["xy"]:
                continue
            if "lat" not in n:
                (n["lat"], n["lon"]), n["coord_src"] = s["xy"], s["xy_src"]
            elif (distance := km((n["lat"], n["lon"]), s["xy"])) > 5:
                self.row("station", "coordinate deviation", "", key[0], k, self.disp(key), "Station", n["kv"], "", "",
                         f"OPC {n['lat']:.4f},{n['lon']:.4f} vs GL {s['xy'][0]:.4f},{s['xy'][1]:.4f} ({distance:.1f} km)")

    def row(self, check, status, opc, cgmes, name, other, kind, kv, ends, other_ends, detail):
        self.rows.append([check, status, self.tso, opc, cgmes, name, other, kind, round(kv) if kv else "", ends, other_ends, detail])
