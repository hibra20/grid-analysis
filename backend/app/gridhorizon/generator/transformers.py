from __future__ import annotations

from collections import defaultdict

from .names import same_voltage

ADDED = "added: the data has no transformer here"


def _lines_at_their_voltage(gb):
    """A line ends at a busbar of its own voltage. Where the data says otherwise, the station gets that level."""
    moved = []
    for l in gb.links:
        if l["kind"] not in ("Line", "Tie line") or l.get("dc"):
            continue
        ends = {side: gb.nodes[l[side]] for side in ("source", "target")}
        levels = [n["kv"] for n in ends.values() if n["kind"] in ("Station", "Foreign") and n["kv"]]
        kv = l["kv"] or max(levels, default=None)
        if not kv:
            continue
        for side, n in ends.items():
            if n["kind"] not in ("Station", "Foreign") or not n["kv"] or same_voltage(n["kv"], kv):
                continue
            before = l[side]
            key = gb.node(n["station"], kv, n["tso"], station_id=n.get("station_id"))
            new = gb.nodes[key]
            for field in ("lat", "lon", "coord_src", "src"):
                if field in n:
                    new.setdefault(field, n[field])
            l[side] = key
            moved.append((l, before, key))
    return moved


def complete(gb):
    """Between two voltage levels there is always a transformer. Missing ones are added and marked."""
    moved = _lines_at_their_voltage(gb)
    dc = {l[side] for l in gb.links if l.get("dc") for side in ("source", "target")}
    parent = {}

    def find(k):
        while parent.setdefault(k, k) != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    for l in gb.links:
        if l["kind"] == "Transformer":
            parent[find(l["source"])] = find(l["target"])
    stations, added = defaultdict(list), []
    for k, n in gb.nodes.items():
        if n["kind"] in ("Station", "Foreign") and n["kv"]:
            stations[n["station"]].append(k)
    for name, keys in stations.items():
        keys.sort(key=lambda k: (-gb.nodes[k]["kv"], k))
        for x, y in zip(keys, keys[1:]):
            if gb.nodes[x]["kv"] == gb.nodes[y]["kv"]:
                parent[find(y)] = find(x)
        for n, low in enumerate(keys):
            higher = [k for k in keys[:n] if gb.nodes[k]["kv"] != gb.nodes[low]["kv"]]
            if not higher or any(find(k) == find(low) for k in higher):
                continue
            high = higher[-1]
            a, b = gb.nodes[high], gb.nodes[low]
            word = "Converter" if (high in dc) != (low in dc) and not same_voltage(a["kv"], b["kv"]) \
                and any(l.get("dc") and l["kv"] in (a["kv"], b["kv"]) for l in gb.links) else "Transformer"
            parent[find(low)] = find(high)
            added.append({
                "source": high, "target": low, "name": f"{word} {name} {a['kv']}/{b['kv']} (added)", "kind": "Transformer",
                "kv": a["kv"], "spec": "", "mRID": "", "tso": a["tso"], "how": ADDED, "src": "added", "added": True,
                "match": {"method": "", "status": "added"}})
    gb.links += added
    return {"transformers": added, "moved": moved}
