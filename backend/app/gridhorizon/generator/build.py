from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field

from .. import ratings
from ..progress import log, step
from ..excel import PlanError
from . import assets
from .graph import LINE_KINDS, GraphBuilder
from .layout import basemap, layout, schematic
from .names import CATEGORY_ORDER
from .quality import Checker
from .reconcile import HEADER, Reconciler
from .sea import survey

SYMBOLS = json.loads(Path(__file__).with_name("symbols.json").read_text(encoding="utf-8"))
REPORT_HEADER = ["ELEMENT ID", "TSO", "ELEMENT-TYPE", "name", "status", "target", "assignment"]


class Options(BaseModel):
    tsos: list[str] = Field(default_factory=list)
    excel_tsos: Optional[list[str]] = None  # operators taken from the equipment list; None takes all
    neighbors: Literal["stub", "none"] = "stub"
    busbars: bool = True
    generation: bool = True
    injections: Literal["all", "gen", "none"] = "all"
    levels: Optional[list[Annotated[float, Field(gt=0)]]] = Field(default=None, min_length=1)  # voltages in kV that are drawn; None decides by the files
    min_kv: Optional[float] = Field(default=None, gt=0)
    transformer_min_kv: Optional[float] = Field(default=None, gt=0)


def _courses(gb, places, geo):
    """Every line with the parts of its course the files have."""
    for l in gb.links:
        parts = [p for i in l.get("cg", {}).get("ids", ()) if l["kind"] in LINE_KINDS and len(p := places.get(i, ())) > 1]
        yield l, [[geo.xy(*point) for point in p] for p in parts]


def _meet(gb, places, geo):
    """A border node without coordinates of its own lies where the courses of its lines end, not somewhere between the stations."""
    ends = defaultdict(list)
    for l, parts in _courses(gb, places, geo):
        for k, other in ((l["source"], l["target"]), (l["target"], l["source"])) if parts else ():
            if gb.nodes[k]["kind"] == "Border node" and "lat" not in gb.nodes[k]:
                far = gb.nodes[other]["x"], gb.nodes[other]["y"]
                ends[k].append(max((p for part in parts for p in (part[0], part[-1])), key=lambda p: math.dist(p, far)))
    for k, points in ends.items():
        gb.nodes[k]["x"], gb.nodes[k]["y"] = (fmean(p[i] for p in points) for i in (0, 1))


def _routes(gb, places, geo):
    """The real course of a line, from one end to the other, where the files have it."""
    for l, parts in _courses(gb, places, geo):
        a, b = ((n["x"], n["y"]) for n in (gb.nodes[l["source"]], gb.nodes[l["target"]]))
        at, course, known = a, [a], bool(parts)
        while parts:
            part, turned = min(((p, t) for p in parts for t in (False, True)), key=lambda c: math.dist(at, c[0][-1 if c[1] else 0]))
            parts.remove(part)
            for point in reversed(part) if turned else part:
                if math.dist(point, course[-1]) > 1 and math.dist(point, b) > 1:
                    course.append(point)
            at = part[0 if turned else -1]
        if known:  # also a straight one, which is not a guess
            l["route"] = [[round(x, 1), round(y, 1)] for x, y in (*course, b)]


def generate(dataset, options=None, memory=None, wgs84=True):
    """(network, memory): the network of the files, and what later lists may be completed from."""
    options = options or Options()
    if options.excel_tsos is not None:
        dataset.lists = dataset.lists.only(options.excel_tsos)
    listed = dataset.lists
    step("network")
    unread = [name for name in dataset.excel if name not in listed.files]
    memory = listed.remember(memory or {}) if listed.elements else memory or {}
    gb = GraphBuilder(listed, options.tsos, options.neighbors, options.busbars, options.generation, options.levels)
    reconciler = Reconciler(dataset, options.min_kv, options.injections, options.transformer_min_kv, wgs84, options.levels) \
        if dataset.objects else None
    gb.build(reconciler)
    if not gb.nodes:
        if options.tsos and gb.available:
            raise PlanError("None of the selected TSOs has equipment in the files. Available: " + ", ".join(sorted(gb.available)) + ".")
        raise PlanError("No network can be made from these files: no line, station or transformer could be placed." + "".join(
            f" {name} has no sheet with the column ELEMENT ID." for name in unread))
    survey(gb, reconciler.o if reconciler else {}, reconciler.places if reconciler else {})
    step("layout")
    placed = sum("lat" in n for n in gb.nodes.values())
    log(f"{placed:,} of {len(gb.nodes):,} places have coordinates" + (", the others are placed beside their neighbours" if 0 < placed < len(gb.nodes) else ""))
    geo = layout(gb.nodes, gb.links)
    log("Geographic view arranged" if geo else "Free arrangement made")
    schematic(gb.nodes, gb.links)
    log("Order for the single-line view made")
    if geo and reconciler:
        _meet(gb, reconciler.places, geo)
        _routes(gb, reconciler.places, geo)
        log(f"{sum('route' in l for l in gb.links):,} connections follow their real course")
    degree = Counter(k for l in gb.links for k in (l["source"], l["target"]))
    order = {c: i for i, c in enumerate(CATEGORY_ORDER)}

    def shown(k, n):
        found = {key: n.get(key) for key in ("cat", "kind", "tso", "kv", "lat", "lon", "station", "station_id", "uid", "extra",
                                             "virtual", "symbol", "cgmes", "siting")}
        return found | {
            "id": k, "x": round(n["x"], 1), "y": round(n["y"], 1), "sx": round(n["sx"], 1), "sy": round(n["sy"], 1),
            "deg": degree[k], "est": n.get("est", False), "loose": n.get("loose", False), **({"apart": True} if n.get("apart") else {}), "src": n.get("src", "OPC"),
            "coord_src": n.get("coord_src") or ("layout (estimated)" if n["kind"] in ("Station", "Foreign") else None)}
    data = {
        "meta": {"tsos": sorted(gb.sel), "available": sorted(gb.available), "unknown": gb.unknown, "excel": listed.files, "excel_created": listed.created,
                 "excel_columns": listed.columns, "excel_missing": listed.missing, "swapped": listed.swapped,
                 "cgmes_models": gb.models, "cgmes": gb.cgmes_info, "files": [f.name for f in dataset.files],
                 "elements": len(gb.own), "by_type": Counter(e["type"] for e in gb.own), "options": options.model_dump(exclude={k for k in ("excel_tsos", "levels") if getattr(options, k) is None})},
        "cats": sorted({n["cat"] for n in gb.nodes.values()}, key=lambda c: order.get(c, 99)),
        "geo": geo is not None, "scale": geo and round(geo.scale, 6), "map": basemap(gb.nodes, geo), "symbols": SYMBOLS,
        "nodes": [shown(k, n) for k, n in gb.nodes.items()],
        "links": gb.links, "report": gb.report_rows, "report_header": REPORT_HEADER, "cgmes_report": gb.cgmes_rows,
        "cgmes_header": HEADER, "multipods": assets.multipods(gb)}
    data["assets"], data["stations"], data["sites"] = assets.build(gb, data)
    ratings.add(data["assets"], dataset)
    log(f"{len(data['sites']):,} stations and {len(data['assets']):,} assets on the map")
    step("quality")
    data["quality"], data["kpis"] = Checker(gb, data, listed.created, dataset.issues, unread).run()
    return data, memory
