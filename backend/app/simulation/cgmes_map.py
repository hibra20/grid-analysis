"""Network maps generated from a dropped CGMES data set (app/gridhorizon, the unchanged GridHorizon generator).

`build` turns the files into the network the browser draws as geographic map and single line. `save` keeps the drawings
in the map folder, each with `<map>.cgmes.json` beside it: the CGMES mRIDs of every drawn object. Through them maps.py
links the drawing to the elements of whichever results database is open.
"""

import json
import os
import re
from pathlib import Path
from uuid import uuid4

from app.gridhorizon import cgmes
from app.gridhorizon.excel import PlanError
from app.gridhorizon.generator import Options, generate
from app.gridhorizon.generator.assets import DERIVED
from app.gridhorizon.generator.cgmes_network import Tables, _node
from app.gridhorizon.generator.graph import LINE_KINDS
from app.gridhorizon.generator.names import same_voltage
from app.simulation import maps

SUFFIX = ".cgmes.json"
FORMAT = "gridlens-cgmes-map/1"
VIEWS = {"geo": "Geokarte", "plan": "Single Line"}
# What the browser needs to draw; reports and quality lists of the generator stay here.
_DRAWN = ("meta", "cats", "geo", "scale", "map", "symbols", "nodes", "links", "assets", "stations", "sites")
_LETTERS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"})


def plain_id(text):
    """One spelling of an mRID: "_x", "#_x", "urn:uuid:x" and "X" are the same object."""
    return str(text or "").strip().removeprefix("#").removeprefix("urn:uuid:").lstrip("_").lower()


def map_name(text):
    """A usable file name from the name of the dropped files."""
    found = re.sub(r"[^A-Za-z0-9._ -]+", " ", str(text or "").translate(_LETTERS))
    found = re.sub(r"\s+", " ", found).strip(" ._-")[:90].rstrip(" ._-")
    return found or "CGMES-Netz"


def _busbars(objects, nodes):
    """{station record id: mRIDs of its nodes and busbar sections}, the one with most connections first."""
    tables = Tables(objects)
    levels = {}
    for level, station in tables.vl_sub.items():
        kv = tables.nominal.get(objects[level].get("VoltageLevel.BaseVoltage"))
        levels.setdefault(station, []).append((kv, level))

    def connections(identifier):
        ends = tables.terminals.get(identifier)  # a busbar section counts as the node it is connected to
        return tables.others_at[_node(ends[0][2]) if ends else identifier]

    found = {}
    for node in nodes:
        inside = [identifier for kv, level in levels.get(node.get("station_id"), ())
                  if kv is None or not node["kv"] or same_voltage(kv, node["kv"]) for identifier in tables.inside[level]]
        if inside and node.get("aid"):
            found[node["aid"]] = sorted(set(inside), key=lambda i: (-connections(i), i))
    return found


def _identifiers(network, objects):
    """{data-id of a drawn object: its mRIDs}."""
    found = {}
    for asset in network["assets"]:
        given = (asset["sources"].get("cgmes") or {}).get("mRID") or []
        found[asset["id"]] = [given] if isinstance(given, str) else list(given)
    parts = {}
    for link in network["links"]:
        if link["kind"] in LINE_KINDS and link["how"] != DERIVED:
            parts.setdefault(link.get("aid") or link["gid"], []).append(link)
    for asset, links in parts.items():
        if len(links) > 1:  # drawn as <asset>-1, <asset>-2, …: each leg with its own line segment
            for number, link in enumerate(links, 1):
                found[f"{asset}-{number}"] = list((link.get("cg") or {}).get("ids") or found.get(asset, ()))
    found.update(_busbars(objects, network["nodes"]))
    return {key: ids for key, values in found.items() if (ids := [i for i in map(plain_id, values) if i])}


def _without_guesses(network):
    """Leave out transformers the files do not contain; the generator adds one wherever a station seems to lack it."""
    guessed = {link.get("aid") for link in network["links"] if link.get("added")}
    network["links"] = [link for link in network["links"] if not link.get("added")]
    network["assets"] = [asset for asset in network["assets"] if asset["id"] not in guessed]
    return len(guessed)


def build(files):
    """The network of the files ([(name, binary stream)]). Raises ValueError with the reason when there is none."""
    data = cgmes.read(files, complete=True)
    cgmes.general(data)
    failed = next((issue for issue in data.issues if issue.severity == "error"), None)
    if failed:
        raise ValueError(f"{failed.sheet}: {failed.message}")
    if not data.objects:
        raise ValueError("Die Dateien enthalten kein CGMES-Netz (EQ-Profil fehlt).")
    try:
        network, _memory = generate(data, Options(), {}, cgmes.wgs84(data))
    except PlanError as error:
        raise ValueError(str(error)) from None
    left_out = _without_guesses(network)
    return {
        "network": {key: network[key] for key in _DRAWN},
        "ids": _identifiers(network, data.objects),
        "notes": list(dict.fromkeys(f"{issue.sheet}: {issue.message}" for issue in data.issues))[:20],
        "stations_without_transformer": left_out,
    }


def _write(path, text):
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(text, encoding="utf-8", newline="")
    os.replace(temporary, path)


def _layers(svg, ids):
    """{layer id of the drawing: mRIDs}: what the SVG names by data-id. Refuses a drawing that maps.py could not show."""
    drawn = set(maps.element_layers(svg))
    found = {}
    for node in maps.parse(svg).iter():
        layer, key = node.get("id"), node.get("data-id")
        if layer in drawn and key in ids:
            found[layer] = ids[key]
    return found


def save(name, views, ids):
    """Keep the drawings of a data set. The same name again replaces them; a map from elsewhere is never replaced."""
    chosen = {view: svg for view, svg in views.items() if view in VIEWS and svg}
    if not chosen:
        raise ValueError("Keine Zeichnung übergeben.")
    folder = maps.folder()
    base = map_name(name)
    targets = {view: folder / f"{base} - {title}.svg" for view, title in VIEWS.items()}
    for target in targets.values():
        if target.is_file() and not target.with_name(target.stem + SUFFIX).is_file():
            raise FileExistsError(f"Die Karte {target.name} gibt es schon und sie stammt nicht aus CGMES.")
    contents = {}
    for view, svg in chosen.items():
        if len(svg.encode()) > maps.MAX_BYTES:
            raise ValueError(f"Die Zeichnung ist größer als {maps.MAX_BYTES // (1024 * 1024)} MB.")
        contents[view] = svg, json.dumps({"format": FORMAT, "layers": _layers(svg, ids)})
    folder.mkdir(parents=True, exist_ok=True)
    for view, target in targets.items():
        beside = target.with_name(target.stem + SUFFIX)
        if view in contents:
            svg, links = contents[view]
            _write(beside, links)
            _write(target, svg)
        else:  # the earlier data set of this name had coordinates, this one has none
            target.unlink(missing_ok=True)
            beside.unlink(missing_ok=True)
    return [targets[view].stem for view in VIEWS if view in contents]


def read_links(path):
    """{layer id: [mRIDs]} of a generated map; empty when the file is missing or not readable."""
    try:
        found = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    layers = found.get("layers") if isinstance(found, dict) and found.get("format") == FORMAT else None
    return layers if isinstance(layers, dict) else {}
