from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path

import numpy as np

from .graph import LINE_KINDS
from .names import km

_MAP = Path(__file__).with_name("europe_map.geojson")
SEAS = [("North Sea", 55.2, 5.2), ("Baltic Sea", 55.3, 15.9), ("Norwegian Sea", 65.5, 3.0), ("Atlantic Ocean", 47.0, -11.0), ("Bay of Biscay", 45.2, -4.6),
        ("English Channel", 50.05, -1.9), ("Irish Sea", 53.8, -5.0), ("Mediterranean Sea", 38.6, 5.6), ("Adriatic Sea", 43.0, 15.2),
        ("Tyrrhenian Sea", 40.2, 12.2), ("Aegean Sea", 38.6, 25.1), ("Black Sea", 43.6, 33.5), ("Gulf of Bothnia", 61.6, 19.6), ("Ionian Sea", 37.6, 18.6)]
COAST = 3.0  # km the coast of the map may be wrong by
_ROW, _STEP = 0.01, 4.0
_OFFSHORE = re.compile(r"\b(off-?shore|owp|owf)\b|\bon see\b|seewind|nearshore", re.I)
_ONSHORE = re.compile(r"\bon-?shore\b", re.I)
_CABLE = re.compile(r"see-?kabel|sub-?sea|submarine|zeekabel|offshore|interconnector cable", re.I)
_WIND = re.compile(r"\bwind|windpark|\bow[pf]\b|\bwea\b", re.I)


@lru_cache(maxsize=1)
def _coast():
    rings = [np.array(f["geometry"]["coordinates"][0], float) for f in json.loads(_MAP.read_text(encoding="utf-8"))["features"]
             if f["properties"]["kind"] == "land"]
    return np.concatenate([r[:-1] for r in rings]), np.concatenate([r[1:] for r in rings]), \
        (min(r[:, 0].min() for r in rings), min(r[:, 1].min() for r in rings), max(r[:, 0].max() for r in rings), max(r[:, 1].max() for r in rings))


def on_land(lats, lons):
    """Whether each place lies on land; places beyond the map count as land, because nothing is known there."""
    lats, lons = np.asarray(lats, float), np.asarray(lons, float)
    a, b, (west, south, east, north) = _coast()
    land = (lons <= west) | (lons >= east) | (lats <= south) | (lats >= north)
    rows = np.floor(lats / _ROW).astype(np.int64)
    order = np.argsort(rows, kind="stable")
    low, high = np.minimum(a[:, 1], b[:, 1]), np.maximum(a[:, 1], b[:, 1])
    for part in np.split(order, np.flatnonzero(np.diff(rows[order])) + 1):
        if not len(part):
            continue
        y = (rows[part[0]] + 0.5) * _ROW
        hit = np.flatnonzero((low <= y) & (y < high))
        crossings = np.sort(a[hit, 0] + (y - a[hit, 1]) / (b[hit, 1] - a[hit, 1]) * (b[hit, 0] - a[hit, 0]))
        land[part] |= np.searchsorted(crossings, lons[part]) % 2 == 1
    return land


def from_coast(lat, lon):
    """Kilometres to the nearest coast."""
    a, b, _ = _coast()
    east = 111.32 * math.cos(math.radians(lat))
    ax, ay = (a[:, 0] - lon) * east, (a[:, 1] - lat) * 110.57
    dx, dy = (b[:, 0] - a[:, 0]) * east, (b[:, 1] - a[:, 1]) * 110.57
    t = np.clip(-(ax * dx + ay * dy) / np.maximum(dx * dx + dy * dy, 1e-12), 0, 1)
    return float(np.sqrt((ax + dx * t) ** 2 + (ay + dy * t) ** 2).min())


def at_sea(places):
    """The keys of the places that are clearly at sea."""
    if not places:
        return set()
    keys = list(places)
    land = on_land([places[k][0] for k in keys], [places[k][1] for k in keys])
    return {k for k, dry in zip(keys, land) if not dry and from_coast(*places[k]) > COAST}


def own_places(gb, places):
    """Generation far from its station, such as a wind farm at sea, is drawn where it stands."""
    hosts = {}
    for l in gb.links:
        for k, other in ((l["source"], l["target"]), (l["target"], l["source"])):
            if gb.nodes[k]["cat"] == "Generation":
                hosts.setdefault(k, other)
    for k, host in hosts.items():
        n, at = gb.nodes[k], gb.nodes[host]
        place = (places.get(n["uid"]) or [None])[0] or gb.list.element_coords.get(n["uid"])
        if place and "lat" in at and 5 < km((at["lat"], at["lon"]), place) < 400:
            n["lat"], n["lon"] = place
            n["coord_src"], n["apart"] = "CGMES GL" if places.get(n["uid"]) else "OPC Excel (element)", True


def _of_lines(gb, places, wet):
    """Subsea cables: by an end at sea, by their course, or by their name."""
    courses = {}
    for i, l in enumerate(gb.links):
        a, b = gb.nodes[l["source"]], gb.nodes[l["target"]]
        if l["kind"] not in LINE_KINDS and not (a.get("apart") or b.get("apart")):
            continue
        course = [p for x in l.get("cg", {}).get("ids", ()) for p in places.get(x, ())] if l["kind"] in LINE_KINDS else []
        given = len(course) > 2
        if not given:
            course = [(n["lat"], n["lon"]) for n in (a, b) if "lat" in n]
        if len(course) > 1:
            courses[i] = course, given
    lats, lons, lengths, owner = [], [], [], []
    for i, (course, _) in courses.items():
        for p, q in zip(course, course[1:]):
            length = km(p, q)
            if not 0 < length < 2500:
                continue
            count = max(1, round(length / _STEP))
            for n in range(count):
                t = (n + 0.5) / count
                lats.append(p[0] + (q[0] - p[0]) * t)
                lons.append(p[1] + (q[1] - p[1]) * t)
                lengths.append(length / count)
                owner.append(i)
    sea, whole = {}, {}
    if lats:
        for i, length, dry in zip(owner, lengths, on_land(lats, lons)):
            whole[i] = whole.get(i, 0) + length
            if not dry:
                sea[i] = sea.get(i, 0) + length
    for i, l in enumerate(gb.links):
        if l["kind"] not in LINE_KINDS and i not in courses:
            continue
        wet_km, given = sea.get(i, 0), courses.get(i, (None, False))[1]
        ends = l["source"] in wet or l["target"] in wet
        named = l["kind"] in LINE_KINDS and _CABLE.search(" ".join((l["name"], (l.get("cg") or {}).get("name") or "")))
        if ends and wet_km > 0 or given and wet_km >= 3 or wet_km >= 20 and wet_km >= 0.4 * whole[i]:
            how = "course" if given else "straight line between its ends"
            l["subsea"] = {"km": round(wet_km, 1), "source": f"{how} on the map"}
        elif ends or named:
            l["subsea"] = {"km": None, "source": "station at sea" if ends else "name (derived)"}


def _of_wind(gb, objects, wet):
    hosts = {}
    for l in gb.links:
        for k, other in ((l["source"], l["target"]), (l["target"], l["source"])):
            hosts.setdefault(k, other)
    for k, n in gb.nodes.items():
        if n["cat"] != "Generation":
            continue
        if not n.get("symbol") and _WIND.search(n["name"]):
            n["symbol"] = "Wind"
        thing = objects.get(n["uid"] or "", {})
        unit = objects.get(thing.get("RotatingMachine.GeneratingUnit") or "", {})
        kind = unit.get("WindGeneratingUnit.windGenUnitType", "")
        if n.get("symbol") != "Wind":
            continue
        texts = " ".join([n["name"], *(v for d in (thing, unit) for key, v in d.items() if key.startswith("IdentifiedObject."))])
        host = hosts.get(k)
        if kind.lower().endswith(("offshore", "onshore")):
            siting = "offshore" if kind.lower().endswith("offshore") else "onshore", "CGMES (windGenUnitType)"
        elif "lat" in n:
            siting = "offshore" if k in wet else "onshore", "its position on the map"
        elif _OFFSHORE.search(texts) or _ONSHORE.search(texts):
            siting = "offshore" if _OFFSHORE.search(texts) else "onshore", "name (derived)"
        elif host in wet:
            siting = "offshore", "its station is at sea"
        elif host and "lat" in gb.nodes[host]:
            siting = "onshore", "its station is on land (assumed)"
        else:
            continue
        n["siting"] = {"value": siting[0], "source": siting[1]}
        if siting[0] == "offshore":
            n["symbol"] = "Wind offshore"


def survey(gb, objects, places):
    """Tells land and sea apart: stations at sea, offshore and onshore wind farms, subsea cables."""
    own_places(gb, places)
    wet = at_sea({k: (n["lat"], n["lon"]) for k, n in gb.nodes.items() if "lat" in n})
    for k in wet:
        if gb.nodes[k]["cat"] != "Generation":
            gb.nodes[k]["siting"] = {"value": "offshore", "source": "its position on the map"}
    _of_lines(gb, places, wet)
    _of_wind(gb, objects, wet)
