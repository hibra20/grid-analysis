from __future__ import annotations

import re
from collections import Counter, defaultdict

from ..progress import log
from . import own_tables
from .names import (
    CATEGORY, Codes, Resolver, chosen_voltage, km, node_pairs, norm_key, same_voltage, section_keys, similarity, split_line_name,
    split_station, station_name, voltage_class)

LINE_KINDS = ("Line", "Tie line")
STATION_KINDS = ("Station", "Foreign")
NOT_CHOSEN = "voltage level not chosen (not drawn)"


class GraphBuilder:
    def __init__(self, listed, tsos=None, neighbors="stub", busbars=True, generation=True, levels=None):
        self.list, self.neighbors, self.busbars, self.generation = listed, neighbors, busbars, generation
        self.all = listed.elements
        self.exported = {e["id"] for e in self.all if e.get("own")}
        self.wanted = {t.upper() for t in tsos} if tsos else None
        labels = {e["tso"] for e in self.all}
        self.sel = labels if self.wanted is None else {t for t in labels if t.upper() in self.wanted}
        self.available, self.unused, self.shared_border = set(labels), [], 0
        self.own = [e for e in self.all if e["tso"] in self.sel]
        self.ties = [e for e in self.all if e["tso"] not in self.sel and e["type"] in ("TIE", "DCL")]
        self.levels, self.left_out = levels, []
        if levels:
            self._keep_levels()
        self.parents = set(listed.parent_of.values())
        self.children = defaultdict(list)
        for e in self.all:
            for parent in e["parents"]:
                self.children[parent].append(e["name"])
        self.known_names = listed.known_names()
        self.R = Resolver(self.all, listed.line_stations, Codes(self.all))
        self.known_names |= {norm_key(name) for name, _, _ in self.R.busbar.values()}
        self._index_sections()
        self.nodes, self.links, self.report_rows = {}, [], []
        for e in self.left_out:
            self.report(e, NOT_CHOSEN)
        self.canon, self.by_station, self.own_stations, self.drawn = {}, defaultdict(list), set(), set()
        self.cgmes_rows, self.cgmes_info, self.models = [], [], []

    def _keep_levels(self):
        """Leaves out the rows of other voltages. A transformer is judged by both its sides, see build_transformers."""
        lines = {e["kv"] for e in self.all if e["type"] in ("LINE", "TIE") and e["kv"]}

        def wanted(e):
            if not e["kv"] or e["type"] in ("SUB", "TRA", "DCL") or chosen_voltage(e["kv"], self.levels):
                return True
            # a generator may name its own voltage, which is no level of the network
            return e["type"] not in ("LINE", "TIE") and not chosen_voltage(e["kv"], lines)
        self.left_out = [e for e in self.own if not wanted(e)]
        self.own, self.ties = [e for e in self.own if wanted(e)], [e for e in self.ties if wanted(e)]

    def _index_sections(self):
        self.section_owner, partners = defaultdict(list), defaultdict(set)
        for e in self.all:
            if e["type"] not in ("LINE", "TIE", "DCL"):
                continue
            sections = section_keys(e["spec"])
            if len(sections) == 1:
                self.section_owner[sections[0]].append(e)
            for c1, c2, order in sections:
                partners[c1[:7], order].add(c2[:7])
                partners[c2[:7], order].add(c1[:7])
        self.junctions = {k for k, v in partners.items()
                          if len(v) >= 3 and k[0][0] != "X" and k[0] not in self.R.busbar}

    def junction(self, code, order, kv, tso):
        return self.node(f"Multipod node {code[:7].rstrip('*_ ')} ({order})", kv, tso, "Multipod node", "Multipod node")

    def node(self, name, kv, tso, kind="Station", cat=None, uid=None, station_id=None):
        kv = int(round(kv)) if kv else None
        if kind == "Station":
            name = self.canon.setdefault(norm_key(name) or name, name)
            if tso == "X":
                kv = None
            elif kv:
                near = [self.nodes[k]["kv"] for k in self.by_station[name] if same_voltage(self.nodes[k]["kv"], kv)]
                kv = near[0] if near else kv
            own = next((self.nodes[k]["tso"] for k in self.by_station[name] if self.nodes[k]["kind"] == "Station"), None)
            tso = own or tso
            if tso == "X":
                kind = cat = "Border node"
            elif tso not in self.sel:
                kind = cat = "Foreign"
        key = f"{name} {kv} kV" if kv and kind in STATION_KINDS else name
        if kind == "Foreign" and tso and tso != "?":
            key = f"{key} ({tso})"
        if uid:
            if kind == "Border node" and key in self.nodes and norm_key(key) in self.list.joints and self.nodes[key]["uid"] is None:
                self.nodes[key]["uid"] = uid  # the export and the CGMES files end at the same point of the border
            plain, length = key, 6
            while key in self.nodes and self.nodes[key]["uid"] != uid:
                key, length = f"{plain} ({uid[:length]})", length + 6
                if length > len(uid) + 12:
                    key = f"{plain} ({uid}-{len(self.nodes)})"
        if key not in self.nodes:
            self.by_station[name].append(key)
            self.nodes[key] = {"name": key, "station": name, "kv": kv, "tso": tso or "", "kind": kind,
                               "cat": cat or voltage_class(kv), "extra": [], "uid": uid, "station_id": station_id}
        return key

    def link(self, source, target, e, kind, how):
        self.links.append({"source": source, "target": target, "name": e["name"], "kind": kind,
                           "kv": int(round(e["kv"])) if e["kv"] else None, "spec": e["spec"], "mRID": e["id"],
                           "tso": e["tso"], "start": e["start"], "end": e["end"], "how": how,
                           **({"dc": True} if e["type"] == "DCL" else {})})
        self.drawn.add(e["id"])
        self.report(e, "edge", f"{source} ⇄ {target}", how)

    def report(self, e, status, target="", how=""):
        self.report_rows.append((e["id"], e["tso"], e["type"], e["name"], status, target, how))

    def _split(self, name):
        return split_line_name(name, self.known_names)

    def place_line(self, e, kind):
        if e["id"] in self.drawn:
            return None
        if e["id"] in self.parents:
            return self.report(e, "multipod parent (not drawn)",
                               "segments: " + ", ".join(self.children.get(e["id"], ["see column Multipod"])))
        R, kv, tso = self.R, e["kv"], e["tso"]
        if e["id"] in self.list.line_stations:
            a, b = (split_station(x) for x in self.list.line_stations[e["id"]])
            ta = tb = tso
            if kind == "Tie line":
                other = tso if tso not in self.sel else next(
                    (owner for pair in node_pairs(e["spec"]) for c in pair
                     if c[0] != "X" and (owner := R.codes.tso(c)) and owner not in self.sel), None) or "?"

                def side(name):
                    return tso if norm_key(name) in self.own_stations else R.station_tso.get(norm_key(name)) or other
                ta, tb = side(a[0]), side(b[0])
                if ta not in self.sel and tb not in self.sel and tso in self.sel:
                    ta = tso

            def end(name, level, owner):
                if norm_key(name) not in self.list.joints:
                    if e.get("own") and norm_key(name) not in self.list.stations:
                        owner = "?"  # a station the export does not describe may be one of the CGMES files, whoever runs it
                    return self.node(name, level or kv, owner)
                return self.node(name, kv, "X") if name.startswith("X-node ") else self.node(name, kv, tso, "Multipod node", "Multipod node")
            return self.link(end(*a, ta), end(*b, tb), e, kind, "Station 1/2 (Excel)")
        sections = section_keys(e["spec"])
        legs = [x for key in sections for x in self.section_owner.get(key, []) if x["id"] != e["id"]]
        if (len(sections) > 1 or "..." in e["spec"]) and legs:
            return self.report(e, "aggregate of sections (not drawn)",
                               "sections: " + ", ".join(sorted({x["name"] for x in legs})),
                               "every section exists as its own element")
        if len(sections) == 1 and any((c[:7], sections[0][2]) in self.junctions for c in sections[0][:2]):
            c1, c2, order = sections[0]
            names = self._split(e["name"])
            for c in (c1, c2):
                if names and (c[:7], order) not in self.junctions and not R.known(c):
                    R.learn(c, max(names, key=lambda n: similarity(c, n)))

            def end(c):
                if (c[:7], order) in self.junctions:
                    return self.junction(c, order, kv, tso)
                found = R.resolve(c, kv, tso, True)
                return self.node(found[0], found[1] or kv, found[2])
            return self.link(end(c1), end(c2), e, kind, "UCTE code (section to multipod node)")
        parts = list(node_pairs(e["spec"]))
        if len(parts) > 1:
            return self._multi_part(e, kind, parts)
        found = R.ends(e["spec"], kv, tso, True, need_known=True)
        if found:
            return self._between(found, e, kind, "UCTE code")
        names = self._split(e["name"])
        if e["type"] == "LINE" and names and parts:
            c1, c2 = parts[0]
            straight = similarity(c1, names[0]) + similarity(c2, names[1])
            a, b = names if straight >= similarity(c1, names[1]) + similarity(c2, names[0]) else names[::-1]
            a = R.resolve(c1, kv, tso, True)[0] if R.known(c1) else a
            b = R.resolve(c2, kv, tso, True)[0] if R.known(c2) else b
            R.learn(c1, a)
            R.learn(c2, b)
            return self.link(self.node(a, kv, tso), self.node(b, kv, tso), e, kind, "UCTE code + line name (derived)")
        found = R.ends(e["spec"], kv, tso, True)
        if found:
            return self._between(found, e, kind, "UCTE code (raw)")
        if names:
            return self.link(self.node(names[0], kv, tso), self.node(names[1], kv, tso), e, kind, "line name (derived)")
        return self.report(e, "MISSING", "no end points found")

    def _between(self, found, e, kind, how):
        a, b = (self.node(name, kv or e["kv"], tso) for name, kv, tso in found)
        self.link(a, b, e, kind, how)

    def _multi_part(self, e, kind, parts):
        R, kv, tso = self.R, e["kv"], e["tso"]
        degree = Counter(c[:7] for pair in parts for c in pair)
        ends = [c for pair in parts for c in pair if degree[c[:7]] == 1]
        if len(ends) == 2:
            return self._between([R.resolve(c, kv, tso, True) for c in ends], e, kind,
                                 f"UCTE code ({len(parts)} sections, chain end points)")
        for i, pair in enumerate(parts, 1):
            self._between([R.resolve(c, kv, tso, True) for c in pair],
                          {**e, "name": f"{e['name']} (section {i}/{len(parts)})"}, kind,
                          "UCTE code (multi-terminal section)")
        return None

    def build_lines(self):
        for name, kv, tso in self.list.levels:  # a station of an export stands there without a line, too
            if tso in self.sel and chosen_voltage(kv, self.levels):
                self.node(name, kv, tso)
        for e in self.own:
            if e["type"] == "LINE":
                self.place_line(e, "Line")
        self.own_stations = {norm_key(n["station"]) for n in self.nodes.values() if n["kind"] == "Station"}
        for e in self.own:
            if e["type"] in ("TIE", "DCL"):
                self.place_line(e, "Tie line")
        long_names = [s for s in self.own_stations if len(s) > 3]
        for e in self.ties:
            if self.neighbors == "none":
                self.report(e, "hidden (neighbours switched off)")
                continue
            found, listed = self.R.ends(e["spec"], e["kv"], e["tso"], True), self.list.line_stations.get(e["id"])
            name = norm_key(e["name"])
            if listed and any(norm_key(split_station(x)[0]) in self.own_stations for x in listed) \
                    or found and any(x[2] in self.sel for x in found) or any(s in name for s in long_names):
                self.place_line(e, "Tie line")
            else:
                self.report(e, "not drawn", "no end point in the selected TSOs")
        self._attach_border_nodes()

    def _level(self, station, kv):
        """The node of a station at this voltage; a tie line never ends at another level."""
        nodes = [k for k in self.by_station[station] if self.nodes[k]["kind"] == "Station"]
        if not kv:
            return nodes[0]
        return next((k for k in nodes if same_voltage(self.nodes[k]["kv"], kv)), None) \
            or self.node(station, kv, self.nodes[nodes[0]]["tso"])

    def _attach_border_nodes(self):
        names = [s for s in self._station_names() if len(s) > 3]
        around, done = defaultdict(set), set()
        for l in self.links:
            around[l["source"]].add(l["target"])
            around[l["target"]].add(l["source"])
        for l in list(self.links):
            if l["kind"] != "Tie line":
                continue
            for side in ("source", "target"):
                k = l[side]
                if self.nodes[k]["kind"] != "Border node" or (l["mRID"], k) in done \
                        or any(self.nodes[j]["tso"] in self.sel for j in around[k]):
                    continue
                other = l["target" if side == "source" else "source"]
                if self.nodes[other]["kind"] == "Border node" and any((l["mRID"], x) in done for x in (k, other)):
                    continue
                done.add((l["mRID"], k))
                hit = next((s for s in names if s.lower() in l["name"].lower()), None)
                if hit:
                    self.links.append({**l, "source": self._level(hit, l["kv"]), "target": k,
                                       "name": l["name"] + " (own side)", "spec": "", "how": "tie line name (derived)"})

    def build_transformers(self):
        for e in self.own:
            if e["type"] != "TRA":
                continue
            if len(self.list.sides.get(e["id"], ())) > 1:
                self._transformer_by_sides(e, self.list.sides[e["id"]])
                continue
            found = self.R.ends(e["spec"], e["kv"], e["tso"])
            if not found:
                if not self._transformer_by_name(e):
                    self.report(e, "MISSING", "UCTE code not resolvable" if e["spec"] else "no UCTE code and no station found")
                continue
            if self.levels and all(x[1] for x in found) and not any(chosen_voltage(x[1], self.levels) for x in found):
                self.report(e, NOT_CHOSEN)
                continue
            source, target = self.node(*found[0]), self.node(*found[1])
            if source == target:
                self.nodes[source]["extra"].append(e["name"])
                self.report(e, "station detail", source, "same voltage on both sides")
            else:
                self.link(source, target, e, "Transformer", "UCTE code")

    def _transformer_by_sides(self, e, sides):
        if self.levels and not any(chosen_voltage(kv, self.levels) for _, kv in sides):
            return self.report(e, NOT_CHOSEN)
        ends = list(dict.fromkeys(self.node(name, kv, e["tso"]) for name, kv in sides))
        if len(ends) == 1:
            self.nodes[ends[0]]["extra"].append(e["name"])
            return self.report(e, "station detail", ends[0], "same voltage on both sides")
        star = self.node(f"{e['name']} (3W)", None, e["tso"], "Transformer 3W", "Transformer", e["id"]) if len(ends) > 2 else None
        for end in ends if star else ends[1:]:
            self.link(star or ends[0], end, e, "Transformer", "Station and voltages (Excel)")

    def _transformer_by_name(self, e):
        self.attach_coords()
        station, how = self._find_station(e["name"], self._station_names(), e)
        if not station:
            return False
        name = self.nodes[station]["station"]
        levels = sorted((k for k in self.by_station[name] if self.nodes[k]["kind"] == "Station" and self.nodes[k]["kv"]),
                        key=lambda k: -self.nodes[k]["kv"])
        text = [int(v) for v in re.findall(r"(?<!\d)(\d{2,3})(?!\d)", e["name"])]
        named = [k for k in levels if any(same_voltage(self.nodes[k]["kv"], v) for v in text)]
        if self.levels and len(named) == 1:
            # the other side is a voltage nobody chose; the transformer still leads there
            gone = {e["kv"] for e in self.left_out if e["type"] in ("LINE", "TIE")}
            other = next((v for v in text if chosen_voltage(v, gone)), None)
            named += [self.node(name, other, self.nodes[named[0]]["tso"])] if other else []
        pair = named[:2] if len(named) >= 2 else levels if len(levels) == 2 else None
        if pair:
            self.link(pair[0], pair[1], e, "Transformer", how)
        else:
            self.nodes[station]["extra"].append(e["name"])
            self.report(e, "station detail", station, f"{how}; the voltage levels it connects are not in the list")
        return True

    def _station_names(self):
        return sorted({n["station"] for n in self.nodes.values() if n["kind"] == "Station"}, key=lambda s: (-len(s), s))

    def _find_station(self, name, names, e=None):
        place = self.list.element_coords.get(e["id"]) if e else None
        if place:
            near = [(d, -(n["kv"] or 0), k) for k, n in self.nodes.items() if n["kind"] == "Station" and "lat" in n
                    and (d := km((n["lat"], n["lon"]), place)) <= 3]
            if near:
                distance, _, best = min(near)
                return best, f"nearest station by Excel coordinates ({distance:.1f} km)"
        kv = e["kv"] if e else None
        found, how = self._by_prefix(name, names, kv)
        if found:
            return found, how

        def words(text):
            return re.findall(r"[a-zäöüß]{4,}", text.lower())
        of_name = set(words(name))
        hits = sorted(((len(of_name & set(w)), s, w[0]) for s in names if (w := words(s)) and w[0] in of_name), reverse=True)
        if hits and (len(hits) == 1 or hits[0][0] > hits[1][0]):
            return self._nearest_level(hits[0][1], kv), f"name contains station name word '{hits[0][2]}' (derived)"
        return None, ""

    def _nearest_level(self, station, kv):
        nodes = [k for k in self.by_station[station] if self.nodes[k]["kind"] == "Station"]
        if kv:
            return next((k for k in nodes if same_voltage(self.nodes[k]["kv"], kv)), nodes[0])
        return nodes[0]

    def _by_prefix(self, name, names, kv=None):
        key = norm_key(name)
        found = next((s for s in names if len(norm_key(s)) >= 3 and key.startswith(norm_key(s))), None)
        return (self._nearest_level(found, kv), "name prefix = station (derived)") if found else (None, "")

    def mark_virtual_nodes(self):
        for n in self.nodes.values():
            if n["kind"] == "Station" and norm_key(n["station"]) in self.list.virtual:
                n.update(kind="Multipod node", cat="Multipod node", virtual="multipod node (Excel SUB, column 'Map Multipod')")
        if not self.list.stations:
            return
        lines = defaultdict(list)
        for l in self.links:
            if l["kind"] in LINE_KINDS:
                lines[l["source"]].append(l)
                lines[l["target"]].append(l)
        for k, n in self.nodes.items():
            if n["kind"] != "Station" or norm_key(n["station"]) in self.list.stations or "lat" in n:
                continue
            if len(lines[k]) >= 2 and all(l["mRID"] in self.list.parent_of for l in lines[k]):
                n.update(kind="Multipod node", cat="Multipod node", virtual="multipod node (Excel Station 1/2, no SUB row)")

    def _attach(self, k, e, target, how, kind="Assignment"):
        if target:
            self.link(target, k, e, kind, how)
            self.report_rows[-1] = (*self.report_rows[-1][:4], "node + assignment", f"{k} → {target}", how)
            return
        place = self.list.element_coords.get(e["id"])
        if place:
            self.nodes[k].update(lat=place[0], lon=place[1], coord_src="OPC Excel (element)")
        self.report(e, "node (no connection)", k, "no connection info" + ("; placed at its Excel coordinates" if place else ""))

    def _attach_device(self, k, e, kind="Assignment"):
        """Equipment of an export names the level of the station, or the other equipment, it is connected to."""
        to = e.get("to", "")
        if to not in self.nodes:  # a station that was a neighbour's then has the operator in its name
            name, kv = own_tables.split_node(to)
            to = next((n for n in self.by_station.get(self.canon.get(norm_key(name), name), ()) if kv and same_voltage(self.nodes[n]["kv"], kv)), None) if kv else \
                next((n for n in self.by_station.get(re.sub(r" \[[^\]]*\]$", "", to), ()) if n != k), None)
        self._attach(k, e, to if to != k else None, "Connected to (Excel)", kind)

    def _by_code(self, e, names):
        found = [self.R.resolve(c.strip(), e["kv"], e["tso"]) for c in e["spec"].split(";") if len(c.strip()) >= 7]
        if found and found[0] and found[0][0] in names:
            name, kv, tso = found[0]
            return self.node(name, kv or e["kv"], tso)
        return None

    def build_satellites(self):
        R, ordered = self.R, self._station_names()
        names, fields = set(ordered), {}
        for e in self.own:
            if e["type"] != "PPL":
                continue
            field = self.node(re.sub(r"\s*Generatorve?ld$", "", e["name"]), None, e["tso"], "Generating field",
                              "Generating field", e["id"])
            fields[self.nodes[field]["station"]] = field
            found = next((x for c in next(node_pairs(e["spec"]), ()) if R.known(c)
                          and (x := R.resolve(c, e["kv"], e["tso"])) and x[0] in names), None)
            target, how = (self.node(*found), "UCTE code") if found else self._find_station(e["name"], ordered, e)
            self._attach(field, e, target, how, "Generating field")
        for e in self.own:
            if e["type"] == "DEVICE" and e["device"] == "Busbar" and self.busbars:
                self._attach_device(self.node(e["name"], None, e["tso"], "Busbar", "Busbar", e["id"]), e, "Busbar")
            if e["type"] != "BUB":
                continue
            if not self.busbars:
                self.report(e, "hidden (busbars switched off)")
                continue
            bar = self.node(e["name"], None, e["tso"], "Busbar", "Busbar", e["id"])
            found = R.resolve(e["spec"].split(";")[0], e["kv"], e["tso"]) if e["spec"] else None
            if found:
                self._attach(bar, e, self.node(found[0], found[1] or e["kv"], found[2]), "UCTE code", "Busbar")
            else:
                self._attach(bar, e, *self._by_prefix(station_name(e["name"]), ordered, e["kv"]), "Busbar")
        if not self.generation:
            for e in self.own:
                if e["type"] in ("PROD", "GEN", "DEVICE"):
                    self.report(e, "hidden (generation switched off)")
            return
        for e, k in [(e, self.node(e["name"], None, e["tso"], e["device"], CATEGORY.get(e["device"], "Generation"), e["id"]))
                     for e in self.own if e["type"] == "DEVICE" and e["device"] != "Busbar"]:
            self._attach_device(k, e)
        units = {}
        for e in self.own:
            if e["type"] != "PROD":
                continue
            unit = units[norm_key(e["name"])] = self.node(e["name"] + " [PROD]", None, e["tso"], "Production unit",
                                                          "Generation", e["id"])
            target = self._by_code(e, names)
            self._attach(unit, e, *((target, "UCTE code") if target else self._find_station(e["name"], ordered, e)))
        first = defaultdict(list)
        for unit in units.values():
            first[norm_key(self.nodes[unit]["station"].split()[0])].append(unit)
        for e in self.own:
            if e["type"] != "GEN":
                continue
            k = self.node(e["name"] + " [GEN]", None, e["tso"], "Generator", "Generation", e["id"])
            word = norm_key(e["name"].split()[0]) if e["name"].split() else ""
            if e["name"] in fields:
                self._attach(k, e, fields[e["name"]], "name = generating field")
            elif norm_key(e["name"]) in units:
                self._attach(k, e, units[norm_key(e["name"])], "name = PROD")
            elif target := self._by_code(e, names):
                self._attach(k, e, target, "UCTE code")
            elif len(first.get(word, [])) == 1:
                self._attach(k, e, first[word][0], "first word = PROD (derived)")
            else:
                self._attach(k, e, *self._find_station(e["name"], ordered, e))

    def couple_operators(self):
        """The same station and voltage listed by two TSOs is one place; other voltages need a transformer."""
        linked = {tuple(sorted((l["source"], l["target"]))) for l in self.links}
        for name, keys in list(self.by_station.items()):
            keys = sorted({k for k in keys if self.nodes[k]["kind"] in STATION_KINDS and self.nodes[k]["kv"]},
                          key=lambda k: (-self.nodes[k]["kv"], k))
            for x, y in zip(keys, keys[1:]):
                a, b = self.nodes[x], self.nodes[y]
                if a["kv"] == b["kv"] and tuple(sorted((x, y))) not in linked:
                    self.links.append({
                        "source": x, "target": y, "kind": "Station coupling", "kv": a["kv"], "spec": "", "mRID": "",
                        "name": f"{name} {a['kv']} kV ({a['tso'] or '?'}/{b['tso'] or '?'}, station coupling)",
                        "tso": a["tso"], "how": "same station name, other TSO"})

    @property
    def unknown(self):
        return sorted((self.wanted or set()) - {t.upper() for t in self.available})

    def report_rest(self):
        done = {r[0] for r in self.report_rows}
        for e in self.own:
            if e["id"] in done:
                continue
            if e["type"] == "SUB":
                drawn = [k for k in self.by_station.get(self.canon.get(norm_key(e["name"]), e["name"]), ())
                         if k in self.nodes]
                self.report(e, "station" if drawn else "station without equipment (not drawn)", ", ".join(drawn))
            else:
                self.report(e, "not drawn", f"ELEMENT-TYPE {e['type'] or '(empty)'}")

    def drop_foreign(self):
        foreign = {k for k, n in self.nodes.items() if n["kind"] in ("Foreign", "Border node")}
        gone = {l["mRID"] for l in self.links if l["source"] in foreign or l["target"] in foreign}
        self.links = [l for l in self.links if l["source"] not in foreign and l["target"] not in foreign]
        for k in foreign:
            del self.nodes[k]
        self.report_rows = [r if r[0] not in gone or r[4] != "edge"
                            else (*r[:4], "hidden (neighbours switched off)", r[5], r[6]) for r in self.report_rows]

    def attach_coords(self):
        for n in self.nodes.values():
            if n["kind"] in STATION_KINDS and "lat" not in n:
                place = self.list.coord(n["station"], n["kv"])
                if place:
                    n["lat"], n["lon"], n["coord_src"] = *place, \
                        "OPC Excel (earlier list)" if norm_key(n["station"]) in self.list.recalled else "OPC Excel"

    def build(self, reconcile=None):
        from .transformers import complete

        self.build_lines()
        self.build_transformers()
        if self.own:
            log(f"Equipment list: {len(self.own):,} rows, {len(self.links):,} connections placed")
        self.attach_coords()
        self.build_satellites()
        self.mark_virtual_nodes()
        if reconcile:
            reconcile(self)
        for l in self.links:
            for n in (self.nodes[l["source"]], self.nodes[l["target"]]):
                if n["kind"] == "Foreign" and n["tso"] == "?" and l["mRID"] in self.exported and l["kind"] == "Line":
                    n.update(kind="Station", tso=l["tso"], cat=voltage_class(n["kv"]))
        self.added = complete(self)
        self.couple_operators()
        kinds = Counter(l["kind"] for l in self.links)
        log(f"{len(self.nodes):,} places connected: " + ", ".join(f"{n:,} {kind}" for kind, n in kinds.most_common()))
        if self.neighbors == "none":
            self.drop_foreign()
        self.report_rest()
        self.attach_coords()
        return self
