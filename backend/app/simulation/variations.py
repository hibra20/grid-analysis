"""Network variations of an analysis: its expansion stages, and when equipment is not there or out of service.

Written by the import (powerfactory/variation_states.py). Only the exceptions are kept: equipment without a row exists
during the whole period. An interval holds from `start_t` up to, not including, `end_t`; NULL is no limit.
"""

import json

from app.simulation import maps

ABSENT = ("not_built", "removed")
# A drawing leaves out nodes inside a station, loads and plants on purpose; a missing branch is worth a word.
BRANCHES = ("ElmLne", "ElmTr2", "ElmTr3")


def save(db, assessment_id, stages, changes, element_id):
    """Keep what the import read, inside the caller's transaction; returns the number of pieces of equipment."""
    for table in ("variation_stages", "variation_states"):
        db.execute(f"DELETE FROM {table} WHERE assessment_id=?", (assessment_id,))
    db.executemany("INSERT OR IGNORE INTO variation_stages VALUES(?,?,?,?)",
                   [(assessment_id, row["t"], row["variation"], row["stage"]) for row in stages])
    db.executemany("INSERT INTO variation_states VALUES(?,?,?,?,?,?,?,?,?,?,?)", [
        (assessment_id, element_id(row["key"]), position, row["name"], row["class"], row["key"],
         json.dumps(row["mrids"]), state["state"], state["start"], state["end"], state["stage"])
        for row in changes for position, state in enumerate(row["states"])])
    return len(changes)


def _common(members):
    """The states of one drawn object that stands for several pieces of equipment ([[start, end, state, stage], ...] each).

    It is gone, or out of service, only while every one of them is."""
    if len(members) == 1:
        return members[0]
    low, high = float("-inf"), float("inf")
    cuts = sorted({low, high} | {t for states in members for start, end, *_ in states for t in (start, end) if t is not None})
    found = []
    for a, b in zip(cuts, cuts[1:]):
        now = [next((s for s in states if (low if s[0] is None else s[0]) <= a and b <= (high if s[1] is None else s[1])), None)
               for states in members]
        if None in now:
            continue
        shown = next((s for s in now if s[2] not in ABSENT), now[0])
        start, end = None if a == low else a, None if b == high else b
        if found and found[-1][1] == start and found[-1][2:] == shown[2:]:
            found[-1][1] = end
        else:
            found.append([start, end, *shown[2:]])
    return found


def for_map(db, name, analysis):
    """What the variations of the analysis do to the objects of a map; None when the map does not exist.

    `objects`: [{layers, name, class_name, states: [[start, end, state, stage]]}]. An object is found by the element
    it is assigned to, on a map generated from CGMES also by mRID alone. `not_drawn`: changed branches the map lacks."""
    from app.simulation.cgmes_map import plain_id, read_links  # numpy, which the import in PowerFactory may lack
    matched = maps.match(db, name, analysis)
    if matched is None:
        return None
    analysis = matched["analysis"]
    answer = {"stages": [], "objects": [], "not_drawn": [], "not_drawn_total": 0}
    if db is None or analysis is None:
        return answer
    answer["stages"] = [{"t": t, "label": f"{variation}/{stage}"} for t, variation, stage in db.execute(
        "SELECT t, variation, stage FROM variation_stages WHERE assessment_id=? ORDER BY t, variation, stage", (analysis,))]
    changed, holders = {}, {}
    for row in db.execute("SELECT element_id, name, class_name, mrids, start_t, end_t, state, stage FROM variation_states "
                          "WHERE assessment_id=? ORDER BY element_id, position", (analysis,)):
        found = changed.get(row[0])
        if found is None:
            found = changed[row[0]] = {"name": row[1], "class_name": row[2], "states": []}
            for identifier in json.loads(row[3]):
                holders.setdefault(plain_id(identifier), set()).add(row[0])
        found["states"].append(list(row[4:8]))
    if not changed:
        return answer
    for element, mrid in db.execute("SELECT element_id, mrid FROM elements WHERE assessment_id=? AND mrid IS NOT NULL", (analysis,)):
        holders.setdefault(plain_id(mrid), set()).add(element)
    file = maps.cgmes_file(name)
    links = read_links(file) if file else {}
    assigned = {layer: matched["elements"][index][0] for layer, index in matched["layers"].items()}
    drawn, seen = {}, set()
    for layer in (*matched["layers"], *matched["unmatched_layers"]):
        members = {element for identifier in links.get(layer, ()) for element in holders.get(identifier, ())}
        if layer in assigned and assigned[layer] not in members:
            members = {assigned[layer]}  # a line of the mapping CSV
        seen |= members
        if members and all(element in changed for element in members):
            drawn.setdefault(tuple(sorted(members)), []).append(layer)
    for members, layers in drawn.items():
        states = _common([changed[element]["states"] for element in members])
        if states:
            first = changed[members[0]]
            answer["objects"].append({"layers": layers, "name": first["name"], "class_name": first["class_name"], "states": states})
    missing = sorted((row["class_name"], row["name"]) for element, row in changed.items()
                     if element not in seen and row["class_name"] in BRANCHES)
    answer["not_drawn_total"] = len(missing)
    answer["not_drawn"] = [{"name": title, "class_name": kind} for kind, title in missing[:maps.LIST_LIMIT]]
    return answer
