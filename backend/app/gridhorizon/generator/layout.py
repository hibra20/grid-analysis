from __future__ import annotations

import json
import math
import random
import statistics
from collections import defaultdict
from pathlib import Path

import numpy as np

from .sea import SEAS
from .untangle import spread, untangle

_MAP = Path(__file__).with_name("europe_map.geojson")
_BLOCK = 1_000_000
SATELLITES = {"Busbar", "Generating field", "Generation", "Load", "Compensation", "Equivalent injection", "Converter"}
CORE = {"Station", "Foreign", "Multipod node", "Border node", "Transformer 3W"}


def is_satellite(n):
    return n["cat"] in SATELLITES


class Geo:
    """Lambert conformal conic projection fitted to the network, so that distances are true to scale."""

    def __init__(self, lats, lons, width):
        low, high = min(lats), max(lats)
        self.lon0 = (min(lons) + max(lons)) / 2
        first, second = (math.radians(low + (high - low) * part) for part in (1 / 6, 5 / 6))
        n = math.sin((first + second) / 2) if second - first < 1e-6 else \
            math.log(math.cos(first) / math.cos(second)) / math.log(self._t(second) / self._t(first))
        self.n = n if abs(n) > 1e-3 else 1e-3
        self.f = 6371.0 * math.cos(first) * self._t(first) ** self.n / self.n
        self.x0 = self.y0 = 0.0
        self.scale = 1.0
        points = [self.xy(lat, lon) for lat, lon in zip(lats, lons)]
        self.x0, self.y0 = min(x for x, _ in points), min(y for _, y in points)
        extent = max(max(x for x, _ in points) - self.x0, max(y for _, y in points) - self.y0)
        self.scale = width / max(extent, 1.0)

    @staticmethod
    def _t(lat):
        return math.tan(math.pi / 4 + lat / 2)

    def xy(self, lat, lon):
        lat = math.radians(min(89.5, max(-89.5, lat)))
        rho, turn = self.f / self._t(lat) ** self.n, self.n * math.radians(lon - self.lon0)
        return (rho * math.sin(turn) - self.x0) * self.scale, (rho * math.cos(turn) - self.y0) * self.scale


def _pairs(X, Y, size, moves):
    """All (i, j) in the same or in touching squares of which at least one may move, in blocks."""
    column, row = np.floor_divide(X, size).astype(np.int64), np.floor_divide(Y, size).astype(np.int64)
    column, row = column - column.min() + 1, row - row.min() + 1
    high = int(row.max()) + 2
    codes, first, cell = np.unique(column * high + row, return_index=True, return_inverse=True)
    order = np.argsort(first[cell], kind="stable")
    count = np.bincount(cell)
    begin = np.empty(len(codes), np.int64)
    by_first = np.argsort(first)
    begin[by_first] = np.cumsum(count[by_first]) - count[by_first]
    cell = cell[order]
    place = np.arange(len(order))
    starts, counts = [place + 1], [begin[cell] + count[cell] - place - 1]
    for step in (high, 1 - high, 1, high + 1):
        wanted = codes[cell] + step
        at = np.minimum(np.searchsorted(codes, wanted), len(codes) - 1)
        there = codes[at] == wanted
        starts.append(np.where(there, begin[at], 0))
        counts.append(np.where(there, count[at], 0))
    starts, counts = np.stack(starts, 1), np.stack(counts, 1)
    total = np.cumsum(counts.sum(1))
    cuts = np.unique(np.searchsorted(total, np.arange(_BLOCK, total[-1] + _BLOCK, _BLOCK), side="left") + 1)
    blocks, low = [], 0
    for high in np.minimum(cuts, len(order)):
        s, c = starts[low:high].ravel(), counts[low:high].ravel()
        ends = np.cumsum(c)
        j = order[np.repeat(s - ends + c, c) + np.arange(ends[-1] if len(ends) else 0)]
        i = np.repeat(order[low:high], counts[low:high].sum(1))
        used = moves[i] | moves[j]
        blocks.append((i[used].astype(np.int32), j[used].astype(np.int32)))
        low = high
    return blocks


def _push(DX, DY, i, j, dx, dy):
    """Adds in the order of the pairs, so that the sums do not depend on how they are split into blocks."""
    at = np.stack((i, j), 1).ravel()
    np.add.at(DX, at, np.stack((dx, -dx), 1).ravel())
    np.add.at(DY, at, np.stack((dy, -dy), 1).ravel())


def _relax(xs, ys, movable, edges, k, steps, reach, step, cooling, floor=0.0, pull=0.0, spring=None):
    """Nodes push each other away nearby and lines pull; ``movable`` are the indices that may go."""
    X, Y, movable = np.array(xs, float), np.array(ys, float), np.array(movable, np.int64)
    home, moves = (X[movable], Y[movable]), np.zeros(len(X), bool)
    moves[movable] = True
    A, B = (np.array([e[side] for e in edges], np.int64) for side in (0, 1))
    weight = np.array([e[2] for e in edges], float)
    limit, kk, size, blocks = (reach * k) ** 2, k * k, reach * k * 1.25, []
    for round_ in range(steps):
        if round_ % 5 == 0:
            blocks = _pairs(X, Y, size, moves)
        DX, DY = np.zeros(len(X)), np.zeros(len(X))
        for i, j in blocks:
            dx, dy = X[i] - X[j], Y[i] - Y[j]
            d2 = dx * dx + dy * dy + 0.01
            near = np.flatnonzero(d2 < limit)
            f = kk / d2[near]
            _push(DX, DY, i[near], j[near], dx[near] * f, dy[near] * f)
        dx, dy = X[A] - X[B], Y[A] - Y[B]
        length = np.sqrt(dx * dx + dy * dy) + 1e-9
        f = length / k if spring is None else (length - k * weight) / length * spring
        _push(DX, DY, B, A, dx * f, dy * f)
        dx, dy = DX[movable], DY[movable]
        if pull:
            dx += (home[0] - X[movable]) * pull
            dy += (home[1] - Y[movable]) * pull
        length = np.sqrt(dx * dx + dy * dy) + 1e-9
        f = np.minimum(length, step) / length
        X[movable] += dx * f
        Y[movable] += dy * f
        step = max(step * cooling, floor)
    xs[:], ys[:] = X.tolist(), Y.tolist()


def _neighbours(nodes, links):
    around = {k: set() for k in nodes}
    for l in links:
        around[l["source"]].add(l["target"])
        around[l["target"]].add(l["source"])
    return {k: sorted(v) for k, v in around.items()}


def _levels(nodes, around):
    """Voltage levels and three-winding transformers of one station -> the level that stands for the station."""
    same, leader = defaultdict(list), {}
    for k, n in nodes.items():
        if n["kind"] == "Station" and n.get("station") and not n.get("loose"):
            same[n["station"], n["tso"]].append(k)
    for group in same.values():
        group.sort(key=lambda k: ("x" not in nodes[k], -(nodes[k]["kv"] or 0), k))
        leader.update((k, group[0]) for k in group[1:])
    for k, n in nodes.items():
        homes = {leader.get(j, j) for j in around[k]} if n["kind"] == "Transformer 3W" else ()
        if len(homes) == 1 and nodes[home := next(iter(homes))]["kind"] == "Station":
            leader[k] = home
    return leader


def _beside(nodes, leader, x, y, wanted):
    """Puts the levels below the one that stands for their station, the transformers to its right."""
    count = defaultdict(int)
    for k, first in sorted(leader.items(), key=lambda pair: (-(nodes[pair[0]]["kv"] or 0), pair[0])):
        if k not in wanted or x not in nodes[first]:
            continue
        star = nodes[k]["kind"] == "Transformer 3W"
        count[first, star] += 1
        i = count[first, star]
        nodes[k][x], nodes[k][y] = nodes[first][x] + (30 * i if star else 0), nodes[first][y] + (24 if star else 16 * i)


def layout(nodes, links, width=4000.0):
    around = _neighbours(nodes, links)
    placed = [n for n in nodes.values() if "lat" in n]
    geo = Geo([n["lat"] for n in placed], [n["lon"] for n in placed], width) if len(placed) >= 2 else None
    same = defaultdict(list)
    if geo:
        for n in placed:
            n["x"], n["y"] = geo.xy(n["lat"], n["lon"])
            same[round(n["x"]), round(n["y"])].append(n)
    for group in same.values():
        group.sort(key=lambda n: -(n["kv"] or 0))
        for i, n in enumerate(group[1:], 1):
            n["y"] += 16 * i
            n["x"] += 6 * (i % 2)
    if not nodes:
        return geo
    everything, leader = around, _levels(nodes, around)
    follow = {k for k in leader if "x" not in nodes[k]}
    keys = [k for k in nodes if k not in leader]
    around = {k: set() for k in keys}
    for k, near in everything.items():
        for j in near:
            if (a := leader.get(k, k)) != (b := leader.get(j, j)):
                around[a].add(b)
    around = {k: sorted(v) for k, v in around.items()}
    free = [k for k in keys if "x" not in nodes[k]]
    if free:
        rnd, index = random.Random(1), {k: i for i, k in enumerate(keys)}
        gap = 70.0 if geo else min(160.0, math.sqrt(width * width * 0.8 / len(keys)))
        if not geo:
            right = 0.0
            for part in sorted(components(keys, around), key=len, reverse=True):
                if len(part) < 3:
                    break
                at = {name: i for i, name in enumerate(part)}
                xs, ys = spread(len(part), [(at[a], at[b]) for a in part for b in around[a] if a < b], gap)
                shift = right - min(xs)
                for name, x, y in zip(part, xs, ys):
                    nodes[name]["x"], nodes[name]["y"] = x + shift, y
                right = max(xs) + shift + 3 * gap
        waiting = {name for name in free if "x" not in nodes[name]}
        while waiting:
            reached = [k for k in keys if k in waiting and any("x" in nodes[j] for j in around[k])]
            if not reached:
                start = max(waiting, key=lambda k: (len(around[k]), k))
                nodes[start]["x"], nodes[start]["y"] = rnd.uniform(0, width), rnd.uniform(0, width * 0.8)
                waiting.discard(start)
                continue
            spots = {}
            for k in reached:
                known = [nodes[j] for j in around[k] if "x" in nodes[j]]
                spots[k] = (statistics.fmean(n["x"] for n in known) + rnd.gauss(0, 24),
                            statistics.fmean(n["y"] for n in known) + rnd.gauss(0, 24))
            for k, spot in spots.items():
                nodes[k]["x"], nodes[k]["y"] = spot
                waiting.discard(k)
        X, Y = [nodes[k]["x"] for k in keys], [nodes[k]["y"] for k in keys]
        edges = [(index[a], index[b], 1.0) for a in keys for b in around[a] if a < b]
        _relax(X, Y, [index[x] for x in free], edges, gap, 120 if len(keys) < 4000 else 60, 3, gap * 2, 0.97)
        for x in free:
            nodes[x].update(x=X[index[x]], y=Y[index[x]], est=True)
    _beside(nodes, leader, "x", "y", follow)
    for k in follow:
        nodes[k]["est"] = True
    _rings(nodes, everything)
    _pack_loose(nodes, everything, bool(geo))
    return geo


def _rings(nodes, around):
    children, seen = defaultdict(list), set()
    for k, n in nodes.items():
        if is_satellite(n) and not n.get("apart"):
            hosts = [j for j in around[k] if not is_satellite(nodes[j])] \
                or [j for j in around[k] if nodes[j]["kind"] in ("Generating field", "Production unit")]
            if hosts:
                children[hosts[0]].append(k)
    pending = [(p, 38) for p in list(children) if not is_satellite(nodes[p])]
    while pending:
        host, radius = pending.pop()
        ring = sorted(children.get(host, []), key=lambda x: (nodes[x]["kind"], x))
        for i, k in enumerate(ring):
            if k in seen:
                continue
            seen.add(k)
            turn, away = 2 * math.pi * i / len(ring) + 0.3, radius + 6 * (len(ring) // 12)
            nodes[k].update(x=nodes[host]["x"] + away * math.cos(turn), y=nodes[host]["y"] + away * math.sin(turn), est=True)
            pending.append((k, 22))


def components(nodes, around):
    seen, found = set(), []
    for k in nodes:
        if k in seen:
            continue
        pending, part = [k], []
        seen.add(k)
        while pending:
            at = pending.pop()
            part.append(at)
            for j in around[at]:
                if j not in seen:
                    seen.add(j)
                    pending.append(j)
        found.append(part)
    return found


def _pack_loose(nodes, around, has_places):
    parts = components(nodes, around)
    largest = max(parts, key=len)
    anchored = [p for p in parts if any("lat" in nodes[k] for k in p)] if has_places else [largest]
    held = {id(p) for p in anchored}
    loose = [p for p in parts if id(p) not in held]
    if not loose or not anchored:
        return
    main = [nodes[k] for p in anchored for k in p]
    left = min(n["x"] for n in main)
    width = max(1600, max(n["x"] for n in main) - left)
    top, x, height = max(n["y"] for n in main) + 300, left, 0
    for part in sorted(loose, key=len, reverse=True):
        xs, ys = [nodes[k]["x"] for k in part], [nodes[k]["y"] for k in part]
        w, h = (200, 24) if len(part) == 1 else (max(xs) - min(xs) + 220, max(ys) - min(ys) + 40)
        if x + w > left + width:
            x, top, height = left, top + height + 20, 0
        for k in part:
            n = nodes[k]
            if len(part) == 1:
                n["x"], n["y"] = x, top
            else:
                n["x"] += x - min(xs)
                n["y"] += top - min(ys) + 15
            n["est"] = True
            if len(part) < max(10, len(largest) / 20):
                n["loose"] = True
        x, height = x + w, max(height, h)


def schematic(nodes, links):
    core = [k for k, n in nodes.items() if n["kind"] in CORE and not n.get("loose")]
    if not core:
        core = [k for k, n in nodes.items() if n["kind"] in CORE] or list(nodes)
    if not core:
        return
    around = _neighbours(nodes, links)
    within = set(core)
    leader = {k: first for k, first in _levels(nodes, around).items() if k in within}
    every, core = core, [k for k in core if k not in leader]
    index, edges = {k: i for i, k in enumerate(core)}, []
    for l in links:
        a, b = (index.get(leader.get(l[end], l[end])) for end in ("source", "target"))
        if a is None or b is None or a == b:
            continue
        near = nodes[l["source"]]["station"] == nodes[l["target"]]["station"] or l["kind"] in ("Station coupling", "Transformer")
        edges.append((a, b, 0.25 if near else 1.0))
    X, Y = [nodes[k]["x"] for k in core], [nodes[k]["y"] for k in core]
    lengths = [d for a, b, w in edges if w == 1 and (d := math.hypot(X[a] - X[b], Y[a] - Y[b])) > 0]
    given, rnd = (statistics.median(lengths) if lengths else 100.0) * 0.9, random.Random(7)
    k = min(260.0, max(90.0, given))
    X, Y = [x * k / given for x in X], [y * k / given for y in Y]
    X, Y = [x + rnd.gauss(0, k * 0.02) for x in X], [y + rnd.gauss(0, k * 0.02) for y in Y]
    _relax(X, Y, range(len(core)), edges, k, 160 if len(core) < 3000 else 80, 2.5, k * 0.5,
           0.985 if len(core) < 3000 else 0.97, k * 0.02, 0.08, 0.5)
    untangle(X, Y, edges, k)
    for k_, i in index.items():
        nodes[k_]["sx"], nodes[k_]["sy"] = X[i], Y[i]
    _beside(nodes, leader, "sx", "sy", leader)
    pending = list(every)
    host = {k_: k_ for k_ in every}
    for at in pending:
        for j in around[at]:
            if j not in host and not nodes[j].get("loose"):
                host[j] = host[at]
                anchor, n = nodes[host[at]], nodes[j]
                size = k / given if n.get("apart") else 1
                n["sx"], n["sy"] = anchor["sx"] + (n["x"] - anchor["x"]) * size, anchor["sy"] + (n["y"] - anchor["y"]) * size
                pending.append(j)
    loose = [n for n in nodes.values() if "sx" not in n]
    if loose:
        placed = [n for n in nodes.values() if "sx" in n]
        x0, y0 = min(n["sx"] for n in placed), max(n["sy"] for n in placed) + 300
        left, top = min(n["x"] for n in loose), min(n["y"] for n in loose)
        for n in loose:
            n["sx"], n["sy"] = x0 + n["x"] - left, y0 + n["y"] - top


def basemap(nodes, geo):
    if not geo:
        return None
    world, shapes = json.loads(_MAP.read_text(encoding="utf-8")), {"land": [], "border": [], "label": []}
    for feature in world["features"]:
        shapes[feature["properties"]["kind"]].append(feature)
    lats, lons = [n["lat"] for n in nodes.values() if "lat" in n], [n["lon"] for n in nodes.values() if "lat" in n]
    west, south, east, north = min(lons) - 5, min(lats) - 3, max(lons) + 5, max(lats) + 3

    def drawn(points):
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        if min(xs) > east or max(xs) < west or min(ys) > north or max(ys) < south:
            return []
        return [[[round(v, 1) for v in geo.xy(lat, lon)] for lon, lat in points]]
    return {"land": [ring for f in shapes["land"] for ring in drawn(f["geometry"]["coordinates"][0])],
            "borders": [line for f in shapes["border"] for line in drawn(f["geometry"]["coordinates"])],
            "labels": [[f["properties"]["name"], *point] for f in shapes["label"]
                       for (point,) in drawn([f["geometry"]["coordinates"]])],
            "seas": [[name, *point] for name, lat, lon in SEAS if south < lat < north and west < lon < east
                     for point in [[round(v, 1) for v in geo.xy(lat, lon)]]],
            "projection": [geo.lon0, geo.n, geo.f, geo.x0, geo.y0, geo.scale],  # for the detailed ground, frontend/src/map/basemap.ts
            "src": world["source"]}
