from __future__ import annotations

import math
import os
import re
import statistics
from collections import Counter, defaultdict

from .names import usual_voltage, voltage_in

INJECTIONS = {
    "SynchronousMachine": "Generator", "AsynchronousMachine": "Generator", "EnergyConsumer": "Load",
    "ConformLoad": "Load", "NonConformLoad": "Load", "StationSupply": "Load", "LinearShuntCompensator": "Reactor",
    "NonlinearShuntCompensator": "Reactor", "StaticVarCompensator": "SVC",
    "EquivalentInjection": "Equivalent injection", "ExternalNetworkInjection": "Equivalent injection",
    "EnergySource": "Equivalent injection", "PowerElectronicsConnection": "Power electronics",
    "CsConverter": "Converter", "VsConverter": "Converter",
}
_POWER_ELECTRONICS = {"PowerElectronicsWindUnit": "Wind", "PhotoVoltaicUnit": "Solar"}
BRANCHES = ("ACLineSegment", "SeriesCompensator", "EquivalentBranch", "DanglingLine")


def _f(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _node(terminal):
    return terminal.get("Terminal.ConnectivityNode") or terminal.get("Terminal.TopologicalNode")


def _host(authority):
    return re.sub(r"^https?://", "", authority or "").split("/")[0]


def label_of(authority, filename):
    host = _host(authority)
    if host and host.lower() not in ("unset", "none"):
        return (host.split(".")[-2] if "." in host else host).upper()
    base = os.path.splitext(filename.rpartition(" › ")[2].rpartition("/")[2])[0]
    parts = base.split("_")
    return parts[parts.index("EQ") - 1].upper() if "EQ" in parts and parts.index("EQ") >= 1 else base


class Model:
    """What one issuer describes. References may lead into the objects of the others."""

    def __init__(self, name, label, objects, own, scenario=""):
        self.name, self.label, self.o, self.own, self.scenario = name, label, objects, own, scenario
        self.by_class = defaultdict(list)
        for identifier in own:
            self.by_class[objects[identifier]["_cls"]].append(identifier)

    def of(self, *classes):
        return [(i, self.o[i]) for cls in classes for i in self.by_class.get(cls, ())]


def models(data):
    """One model per issuer of an equipment profile. The boundary set belongs to all of them."""
    issuers = {}
    for file in data.files:
        if file.kind == "cgmes" and "EQ" in file.profiles and "EQ_BD" not in file.profiles:
            authority = data.authorities.get(file.name, "")
            usable = _host(authority).lower() not in ("", "unset", "none")
            issuers[file.name] = authority if usable else file.name
    if not issuers:
        plain = [f.name for f in data.files if f.kind == "cgmes" and not set(f.profiles) - {"EQ"}]
        issuers = {name: name for name in plain}
    members = defaultdict(list)
    for identifier, thing in data.objects.items():
        issuer = issuers.get(thing["_file"])
        if issuer is not None:
            members[issuer].append(identifier)
    names = defaultdict(list)
    for file, issuer in issuers.items():
        names[issuer].append(file)
    labels = {issuer: label_of("" if issuer in files else issuer, files[0]) for issuer, files in names.items()}
    shared = Counter(labels.values())
    found = []
    for issuer, own in members.items():
        label = labels[issuer]
        if shared[label] > 1:
            label = f"{label} ({_host(issuer).rpartition('.')[2].upper() or issuer})"
        found.append(Model(", ".join(names[issuer]), label, data.objects, own,
                           next((s for f in names[issuer] if (s := data.scenarios.get(f))), "")))
    return found


class Network:
    """Stations by voltage, branches, transformers and injections of one model."""

    def __init__(self, model, tables=None):
        self.m, self.o = model, model.o
        self.tables = tables or Tables(model.o)
        self.not_drawn = []
        self.bv, self.bv_learned = dict(self.tables.nominal), {}
        self._voltages()
        self._locations()
        self.stations, self.branches, self.transformers, self.injections = {}, [], [], []
        self._branches()
        self._dc_lines()
        self._coords_from_lines()
        self._transformers()
        self._injections()
        self._finish()

    def name(self, identifier):
        return self.o.get(identifier, {}).get("IdentifiedObject.name", "") or (identifier or "")[:8]

    def _texts(self, thing):
        return [v for key in ("name", "shortName", "description", "aliasName") if (v := thing.get(f"IdentifiedObject.{key}"))]

    def _named_voltage(self, thing, code=False):
        """The voltage the texts of an object state, the surest one."""
        return max((voltage_in(text, code) for text in self._texts(thing)), key=lambda v: v[1], default=(None, 0))

    def _voltages(self):
        """Nominal voltages; where the files lack them (often without EQ_BD) they are read from texts and rated values."""
        evidence, levels = defaultdict(list), {i: d.get("VoltageLevel.BaseVoltage") for i, d in self.m.of("VoltageLevel")}
        open_levels = {i for i, base in levels.items() if base not in self.bv}

        def add(level, base, kv, sure):
            if kv and 1 <= kv <= 1200:
                for key in (level, base):
                    if key and key not in self.bv:
                        evidence[key].append((sure, kv))
        inside = self.tables.inside if open_levels else {}
        for i in open_levels:
            add(i, levels[i], *self._named_voltage(self.o[i]))
            for text in self._texts(self.o[i])[:1]:
                for number in re.findall(r"(?<![\d.,])(\d{2,3}(?:\.\d+)?)(?!\d)", text):
                    if 6 <= float(number) <= 800:
                        add(i, levels[i], float(number), 0.5)
            for thing in inside.get(i, ()):
                kv, sure = self._named_voltage(self.o[thing], code=True)
                add(i, levels[i], kv, sure * 0.9)
                if thing in self.tables.measured:
                    add(i, levels[i], usual_voltage(self.tables.measured[thing]), 1.5)
        for cls in ("PowerTransformerEnd", *BRANCHES):
            for i, d in self.m.of(cls):
                base = d.get("TransformerEnd.BaseVoltage") or d.get("ConductingEquipment.BaseVoltage")
                if base in self.bv:
                    continue
                if cls == "PowerTransformerEnd":
                    kv, sure = _f(d.get("PowerTransformerEnd.ratedU")), 2
                    ends = [self.o.get(d.get("TransformerEnd.Terminal"), {})]
                else:
                    kv, sure = self._named_voltage(d)
                    ends = [t[2] for t in self.tables.terminals.get(i, ())]
                add(None, base, kv, sure * 0.8 if cls != "PowerTransformerEnd" else sure)
                for terminal in ends:
                    level = self.tables.level_at(_node(terminal))
                    if level in open_levels:
                        add(level, None, kv, sure * 0.8)
        for key, found in evidence.items():
            best = max(sure for sure, _ in found)
            values = [kv for sure, kv in found if sure == best]
            middle = statistics.median(values)
            near = [round(v) for v in values if abs(v - middle) <= 0.15 * middle]
            self.bv_learned[key] = float(Counter(near).most_common(1)[0][0] if near else round(middle))
        use, frequency = Counter(levels.values()), Counter()
        for key, kv in self.bv_learned.items():
            frequency[kv] += use[key] or (key in levels)
        for key, kv in list(self.bv_learned.items()):
            better = [w for w in frequency if w != kv and abs(w - kv) <= 0.03 * w and frequency[w] > frequency[kv]]
            if better:
                self.bv_learned[key] = max(better, key=frequency.get)
        self.bv.update(self.bv_learned)
        self.vl_kv = {i: self.bv.get(base) or self.bv.get(i) for i, base in levels.items()}
        self.read_from_text = {i for i in open_levels if self.vl_kv[i]}

    def _locations(self):
        self.sub_xy, by_station = {}, defaultdict(list)
        for level, _ in self.m.of("VoltageLevel"):
            station = self.tables.vl_sub.get(level)
            by_station[station] += self.tables.places.get(level, [])[:1]
        for station, points in by_station.items():
            points = self.tables.places.get(station) or points
            if points:
                self.sub_xy[station] = tuple(statistics.mean(p[n] for p in points) for n in (0, 1))
        self.xy_src = {s: "CGMES GL (station)" for s in self.sub_xy}

    def end(self, terminal, kv_hint=None):
        node = _node(terminal)
        holder = self.o.get(node, {})
        if holder.get("_file") in self.tables.boundary:
            return "boundary", node
        container = holder.get("ConnectivityNode.ConnectivityNodeContainer") \
            or holder.get("TopologicalNode.ConnectivityNodeContainer")
        container = self.tables.bay_vl.get(container, container)
        station = self.tables.vl_sub.get(container)
        if station:
            kv = self.vl_kv.get(container) or self.bv.get(self.o[container].get("VoltageLevel.BaseVoltage")) or kv_hint
            entry = self.stations.setdefault((station, kv), {
                "id": station, "kv": kv, "name": self.name(station),
                "desc": self.o.get(station, {}).get("IdentifiedObject.description", ""),
                "vls": set(), "xy": self.sub_xy.get(station), "learned": container in self.read_from_text})
            entry["vls"].add(container)
            return "station", station, kv
        return ("junction" if container and container in self.o else "boundary"), node

    def _kv(self, thing):
        return self.bv.get(thing.get("ConductingEquipment.BaseVoltage"))

    def _branches(self):
        segments = []
        for i, d in self.m.of(*BRANCHES):
            terminals = [t for t in self.tables.terminals.get(i, []) if _node(t[2])]
            dangling = d["_cls"] == "DanglingLine"
            if len(terminals) != 2 and not (dangling and terminals):
                self.not_drawn.append((i, self.name(i), d["_cls"], self._kv(d),
                                       f"{len(terminals)} of 2 ends are connected to a node"))
                continue
            kv, learned = self._kv(d), d.get("ConductingEquipment.BaseVoltage") in self.bv_learned
            if not kv:
                own, sure = self._named_voltage(d)
                if not own:
                    own, sure = self._named_voltage(self.o.get(d.get("Equipment.EquipmentContainer"), {}))
                there = {e[2] for t in terminals if (e := self.end(t[2]))[0] == "station" and e[2]}
                kv = own if sure == 3 or not there else next(iter(there)) if len(there) == 1 else own or max(there)
                learned = bool(kv)
            ends = [self.end(t[2], kv) for t in terminals]
            nodes = [(t[1], _node(t[2])) for t in terminals]
            if dangling:
                ends, nodes = ends[:1] + [("boundary", "X:" + i)], nodes[:1] + [(None, "X:" + i)]
            segments.append({
                "ids": [i], "cls": d["_cls"], "name": self.name(i), "kv": kv, "ends": ends, "terms": nodes, "learned": learned,
                "line": d.get("Equipment.EquipmentContainer"), "length": _f(d.get("Conductor.length")),
                "r": _f(d.get("ACLineSegment.r")), "x": _f(d.get("ACLineSegment.x")),
                "eic": d.get("IdentifiedObject.energyIdentCodeEic", ""), "geo": self.tables.places.get(i)})
        self.branches = self._merged(segments)
        for s in self.branches:
            s["line_name"] = self.name(s["line"]) if self.o.get(s["line"], {}).get("_cls") == "Line" else ""

    def _merged(self, segments):
        """Sections that meet at a point where nothing else is connected are one line."""
        at = defaultdict(list)
        for k, segment in enumerate(segments):
            for e in segment["ends"]:
                if e[0] == "junction":
                    at[e[1]].append(k)
        alive = set(range(len(segments)))
        for joint in list(at):
            meeting = [k for k in at[joint] if k in alive]
            if len(meeting) != 2 or meeting[0] == meeting[1] or self.tables.others_at.get(joint, 0) > 2:
                continue
            a, b = segments[meeting[0]], segments[meeting[1]]
            ea = next(n for n, e in enumerate(a["ends"]) if e != ("junction", joint)) \
                if a["ends"].count(("junction", joint)) == 1 else None
            eb = next(n for n, e in enumerate(b["ends"]) if e != ("junction", joint)) \
                if b["ends"].count(("junction", joint)) == 1 else None
            if ea is None or eb is None or (a["kv"] and b["kv"] and a["kv"] != b["kv"]):
                continue

            def total(key):
                known = [v for v in (a[key], b[key]) if v is not None]
                return sum(known) if len(known) == 2 else None

            segments[meeting[0]] = {
                **a, "ids": sorted(a["ids"] + b["ids"]), "ends": [a["ends"][ea], b["ends"][eb]],
                "terms": [a["terms"][ea], b["terms"][eb]], "via": a.get("via", []) + b.get("via", []) + [joint],
                "length": total("length"), "r": total("r"), "x": total("x"), "kv": a["kv"] or b["kv"],
                "eic": ", ".join(dict.fromkeys(filter(None, (a["eic"], b["eic"])))),
                "name": a["name"] if a["line"] and a["line"] == b["line"] or a["name"] == b["name"] else f"{a['name']} + {b['name']}",
                "geo": self._joined(a["geo"], b["geo"]),
                "reached": (a.get("reached", (bool(a["geo"]),) * 2)[ea], b.get("reached", (bool(b["geo"]),) * 2)[eb])}
            alive.discard(meeting[1])
            far = b["ends"][eb]
            if far[0] == "junction":
                at[far[1]] = [meeting[0] if k == meeting[1] else k for k in at[far[1]]]
        return [segments[k] for k in sorted(alive)]

    @staticmethod
    def _joined(a, b):
        """Two courses as one, from the far end of ``a`` to that of ``b``: the files draw each in either direction."""
        if not a or not b:
            return a or b
        return min(((p + q, math.dist(p[-1], q[0])) for p in (a, a[::-1]) for q in (b, b[::-1])), key=lambda c: c[1])[0]

    def _dc_lines(self):
        """A DC line runs from converter to converter; what lies between them on the DC side is passed through."""
        for i, d in self.m.of("DCLineSegment"):
            nodes = self.tables.dc_nodes.get(i, [])
            ends, inner = [], []
            for node in nodes[:2]:
                converter = self._converter(node, i)
                terminals = self.tables.terminals.get(converter, []) if converter else []
                if terminals:
                    ends.append(self.end(terminals[0][2], None))
                    inner.append((converter, node))
            if len(ends) != 2:
                self.not_drawn.append((i, self.name(i), "DCLineSegment", None,
                                       f"{len(ends)} of 2 ends lead to a converter that is connected to the network"))
                continue
            self.branches.append({
                "ids": [i], "cls": "DCLineSegment", "name": self.name(i), "kv": None, "ends": ends, "terms": inner,
                "line": d.get("Equipment.EquipmentContainer"), "length": _f(d.get("Conductor.length")),
                "r": _f(d.get("DCLineSegment.resistance")), "x": None, "eic": d.get("IdentifiedObject.energyIdentCodeEic", ""),
                "geo": self.tables.places.get(i), "dc": True,
                "line_name": self.name(d.get("Equipment.EquipmentContainer")) if d.get("Equipment.EquipmentContainer") in self.o else ""})

    def _converter(self, node, origin):
        seen, pending = {node}, [node]
        while pending:
            at = pending.pop(0)
            for equipment in self.tables.dc_at.get(at, []):
                kind = self.o.get(equipment, {}).get("_cls")
                if kind in ("CsConverter", "VsConverter"):
                    return equipment
                if equipment == origin or kind == "DCLineSegment":
                    continue
                for other in self.tables.dc_nodes.get(equipment, []):
                    if other not in seen:
                        seen.add(other)
                        pending.append(other)
        return None

    def _coords_from_lines(self):
        candidates = defaultdict(list)
        for b in self.branches:
            route, ends = b.get("geo"), b["ends"]
            if not route or len(route) < 2:
                continue
            for n, (end, other) in enumerate(((ends[0], ends[1]), (ends[1], ends[0]))):
                if end[0] != "station" or end[1] in self.sub_xy or not b.get("reached", (True, True))[n]:
                    continue  # placed already, or the section that ends there has no course
                there = self.sub_xy.get(other[1]) if other[0] == "station" else None
                if there:
                    point = max((route[0], route[-1]), key=lambda q: (q[0] - there[0]) ** 2 + (q[1] - there[1]) ** 2)
                else:
                    point = route[-1 if n else 0]
                candidates[end[1]].append(point)
        for station, points in candidates.items():
            self.sub_xy[station] = tuple(statistics.mean(p[n] for p in points) for n in (0, 1))
            self.xy_src[station] = "CGMES GL (line end)"

    def _transformers(self):
        ends = defaultdict(list)
        for _, d in self.m.of("PowerTransformerEnd"):
            ends[d.get("PowerTransformerEnd.PowerTransformer")].append(d)
        for t, windings in ends.items():
            windings.sort(key=lambda d: _f(d.get("TransformerEnd.endNumber")) or 0)
            sides = []
            for d in windings:
                terminal = self.o.get(d.get("TransformerEnd.Terminal"), {})
                rated = _f(d.get("PowerTransformerEnd.ratedU"))
                kv = self.bv.get(d.get("TransformerEnd.BaseVoltage")) or rated
                sides.append((self.end(terminal, kv), rated, _f(d.get("PowerTransformerEnd.ratedS")),
                              d.get("TransformerEnd.Terminal"), _node(terminal)))
            self.transformers.append({"id": t, "name": self.name(t), "sides": sides})

    def _injections(self):
        for i, d in self.m.of(*INJECTIONS):
            cls = d["_cls"]
            terminals = [t for t in self.tables.terminals.get(i, []) if _node(t[2])]
            if not terminals:
                self.not_drawn.append((i, self.name(i), cls, self._kv(d), "not connected to a node"))
                continue
            kind, unit = INJECTIONS[cls], self.o.get(d.get("RotatingMachine.GeneratingUnit"), {})
            if kind == "Generator":
                kind = re.sub(r"GeneratingUnit$", "", unit.get("_cls", "")) or "Generator"
                if "condenser" in d.get("SynchronousMachine.type", "") and not unit:
                    kind = "Condenser"
            elif kind == "Power electronics":
                kind = self.tables.units.get(i, kind)
            elif cls in ("LinearShuntCompensator", "NonlinearShuntCompensator"):
                susceptance = _f(d.get("LinearShuntCompensator.bPerSection")) if cls.startswith("Linear") \
                    else self.tables.shunt_points.get(i)
                kind = "Capacitor" if (susceptance or 0) > 0 else "Reactor"
            power = next((v for key in ("RotatingMachine.p", "EnergyConsumer.p", "EquivalentInjection.p",
                                        "PowerElectronicsConnection.p", "ExternalNetworkInjection.p", "ACDCConverter.p")
                          if (v := _f(d.get(key))) is not None), None)
            self.injections.append({
                "id": i, "cls": cls, "kind": kind, "name": self.name(i), "end": self.end(terminals[0][2], self._kv(d)),
                "ratedS": _f(d.get("RotatingMachine.ratedS")), "maxP": _f(unit.get("GeneratingUnit.maxOperatingP")),
                "p": power, "terms": [(terminals[0][1], _node(terminals[0][2]))]})

    def _finish(self):
        for station in self.stations.values():
            station["xy"] = station["xy"] or self.sub_xy.get(station["id"])
            station["xy_src"] = self.xy_src.get(station["id"]) if station["xy"] else None

    def summary(self):
        kinds = Counter(x["kind"] for x in self.injections)
        return (f"{len(self.stations)} station/voltage nodes, {len(self.branches)} branches, "
                f"{len(self.transformers)} transformers, injections {dict(kinds)}; stations with GL coordinates "
                f"{sum(1 for s in self.stations.values() if s['xy'])}/{len(self.stations)}; "
                f"voltages read from texts and rated values: {sorted(set(self.bv_learned.values()))}")


class Tables:
    """The references all models share, indexed once."""

    def __init__(self, objects, wgs84=True, boundary=()):
        self.boundary = set(boundary)
        self.nominal, self.bay_vl, self.vl_sub = {}, {}, {}
        self.terminals, self.places, points = defaultdict(list), {}, defaultdict(list)
        self.dc_nodes, self.dc_at, self.others_at = defaultdict(list), defaultdict(list), Counter()
        self.shunt_points, locations = {}, []
        self.units = {}
        self.container, self.inside, self.measured = {}, defaultdict(list), {}
        for i, d in objects.items():
            cls = d["_cls"]
            if cls == "BaseVoltage":
                kv = _f(d.get("BaseVoltage.nominalVoltage")) or max(
                    (voltage_in(v) for k, v in d.items() if k.startswith("IdentifiedObject.")), key=lambda v: v[1], default=(None, 0))[0]
                if kv:
                    self.nominal[i] = kv / 1000 if kv > 2000 else kv
            elif cls == "Bay":
                self.bay_vl[i] = d.get("Bay.VoltageLevel")
            elif cls == "VoltageLevel":
                if d.get("VoltageLevel.Substation"):
                    self.vl_sub[i] = d["VoltageLevel.Substation"]
            elif cls == "Terminal":
                order = _f(d.get("ACDCTerminal.sequenceNumber")) or 0
                self.terminals[d.get("Terminal.ConductingEquipment")].append((order, i, d))
                self.others_at[_node(d)] += 1
            elif cls in ("DCTerminal", "ACDCConverterDCTerminal"):
                node = d.get("DCBaseTerminal.DCNode") or d.get("DCBaseTerminal.DCTopologicalNode")
                equipment = d.get("DCTerminal.DCConductingEquipment") or d.get("ACDCConverterDCTerminal.DCConductingEquipment")
                if node and equipment:
                    self.dc_nodes[equipment].append(node)
                    self.dc_at[node].append(equipment)
            elif cls == "SvVoltage":
                if (kv := _f(d.get("SvVoltage.v"))) and kv > 1:
                    self.measured[d.get("SvVoltage.TopologicalNode")] = kv
            elif cls == "NonlinearShuntCompensatorPoint":
                shunt, b = d.get("NonlinearShuntCompensatorPoint.NonlinearShuntCompensator"), _f(d.get("NonlinearShuntCompensatorPoint.b"))
                if b is not None and abs(b) > abs(self.shunt_points.get(shunt, 0)):
                    self.shunt_points[shunt] = b
            elif cls == "PositionPoint" and wgs84:
                x, y = _f(d.get("PositionPoint.xPosition")), _f(d.get("PositionPoint.yPosition"))
                if x is not None and y is not None and abs(x) <= 180 and abs(y) <= 90:
                    points[d.get("PositionPoint.Location")].append((_f(d.get("PositionPoint.sequenceNumber")) or 0, y, x))
            elif cls in _POWER_ELECTRONICS:
                self.units[d.get("PowerElectronicsUnit.PowerElectronicsConnection")] = _POWER_ELECTRONICS[cls]
            elif cls == "Location":
                locations.append((i, d.get("Location.PowerSystemResources")))
            holder = d.get("ConnectivityNode.ConnectivityNodeContainer") or d.get("TopologicalNode.ConnectivityNodeContainer") \
                or (d.get("Equipment.EquipmentContainer") if cls == "BusbarSection" else None)
            if holder:
                self.container[i] = holder
        for i, holder in self.container.items():
            self.inside[self.bay_vl.get(holder, holder)].append(i)
        for found in self.terminals.values():
            found.sort(key=lambda t: (t[0], t[1]))
        for i, owner in locations:
            if owner and i in points:
                self.places[owner] = [(lat, lon) for _, lat, lon in sorted(points[i])]

    def level_at(self, node):
        holder = self.container.get(node)
        return self.bay_vl.get(holder, holder)
