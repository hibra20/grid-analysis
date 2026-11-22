"""Network maps: SVG exported from Figma, layers matched to the elements of an analysis."""

import pytest
from fastapi.testclient import TestClient

from app.simulation import maps, settings, timepoint
from app.simulation.store import ScenarioStore
from tests import ieee39, large_dataset

SVG = """<svg viewBox="0 0 100 100" fill="none" xmlns="http://www.w3.org/2000/svg">
<g id="Frame_1"><rect id="Background" width="100" height="100" fill="white"/>
<g id="Elements">
<path id="Line_L0" d="M0 0L10 10" stroke="#475569"/>
<path id="Line_L0_2" d="M0 5L10 15" stroke="#475569"/>
<rect id="North_Busbar_B0" width="4" height="2" fill="#0F172A"/>
<path id="Old_line_removed" d="M0 0L1 1" stroke="#475569"/>
</g><text id="Label">L0</text></g></svg>"""


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    path = tmp_path_factory.mktemp("maps") / "m.sqlite3"
    large_dataset.build(path, branches=6, cases=1, contingencies=0, window=24)
    (path.parent / "maps").mkdir()
    (path.parent / "maps" / "plant.svg").write_text(SVG, encoding="utf-8")
    return path


@pytest.fixture
def api(database, monkeypatch):
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(database))
    monkeypatch.delenv("OA_MAP_DIR", raising=False)
    from app.main import app
    with TestClient(app) as client:
        yield client


def test_the_example_map_has_one_layer_per_element_of_the_example_network():
    model = ieee39.Ieee39()
    layers = {maps.key(layer) for layer in maps.element_layers(ieee39.map_svg())}
    assert layers == {maps.key(e.loc_name) for e in model.branches + model.buses + model.sources}
    assert len(layers) == 34 + 12 + 39 + 10


def test_layers_match_by_name_or_grid_and_name_and_leftovers_are_reported(database, monkeypatch):
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(database))
    store = ScenarioStore(str(database))
    try:
        result = maps.match(store.db, "plant")
        names = dict(store.db.execute("SELECT element_id, name FROM gl_elements").fetchall())
    finally:
        store.close()
    assert {layer: names[result["elements"][i][0]] for layer, i in result["layers"].items()} == {
        "Line_L0": "Line L0", "Line_L0_2": "Line L0", "North_Busbar_B0": "Busbar B0"}
    assert result["repeated_layers"] == ["Line_L0_2"]  # Figma numbers a repeated layer name
    assert result["unmatched_layers"] == ["Old_line_removed"]  # drawing outside "Elements" is not counted
    assert result["counts"] == {"layers": 4, "matched": 3, "elements": len(names),
                                "elements_without_layer": len(names) - 2}


def test_unsafe_or_unusable_maps_are_refused(database, monkeypatch, tmp_path):
    monkeypatch.setenv("OA_MAP_DIR", str(tmp_path))
    (tmp_path / "entities.svg").write_text('<!DOCTYPE svg [<!ENTITY a "x">]><svg><g id="Elements"/></svg>')
    (tmp_path / "flat.svg").write_text('<svg><path id="Line_L0"/></svg>')
    with pytest.raises(ValueError, match="DOCTYPE"):
        maps.element_layers(maps.read("entities"))
    # A drawing without assignable objects is still a map: it is shown, nothing can be assigned.
    assert maps.element_layers(maps.read("flat")) == []
    assert maps.read("../m") is None and maps.read("missing") is None


def test_map_values_come_as_columns_in_the_order_of_the_matched_elements(database, monkeypatch):
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(database))
    store = ScenarioStore(str(database))
    try:
        scenario = store.db.execute("SELECT id FROM pf_scenarios").fetchone()[0]
        t = store.db.execute("SELECT MIN(t) FROM pf_run_times").fetchone()[0]
        result = maps.values(store, "plant", scenario, t)
        order = [e[1] for e in maps.match(store.db, "plant")["elements"]]
        snapshot = {r["name"]: r for metric in ("loading", "voltage")
                    for r in timepoint.snapshot(store, scenario, t, metric, limit=10_000)["rows"]}
        assert maps.values(store, "plant", "nope", t) is None
    finally:
        store.close()
    assert order == ["Line L0", "Busbar B0"]
    assert result["m"] == [0, 1]  # a branch by loading, a busbar by voltage
    for i, name in enumerate(order):
        assert result["v"][i] == pytest.approx(snapshot[name]["value"], abs=1e-4)
        assert result["r"][i] == pytest.approx(snapshot[name]["ref"], abs=1e-4)


def test_the_map_api_lists_serves_without_scripts_and_matches(api):
    assert [m["name"] for m in api.get("/api/simulation/maps").json()["maps"]] == ["plant"]
    svg = api.get("/api/simulation/maps/plant.svg")
    assert svg.status_code == 200 and svg.headers["content-type"].startswith("image/svg+xml")
    assert "default-src 'none'" in svg.headers["content-security-policy"]
    assert api.get("/api/simulation/maps/plant/match").json()["counts"]["matched"] == 3
    assert api.get("/api/simulation/maps/nope/match").status_code == 404


def test_batched_map_metrics_equal_individual_reads_preserve_missing_times_and_cache_immutable_runs(database,monkeypatch):
    from app.simulation import values
    store=ScenarioStore(str(database))
    try:
        run=store.db.execute("SELECT run_id FROM pf_scenario_runs WHERE kind='OUTAGE' LIMIT 1").fetchone()[0]
        t=store.db.execute('SELECT MIN(t) FROM pf_run_times WHERE run_id=?',(run,)).fetchone()[0]
        expected={metric:timepoint._values_at(database,run,metric,t) for metric in maps.METRICS}
        timepoint._SAMPLE_CACHE.clear()
        original=values.query
        calls=[]
        def counted(*args,**kwargs):
            calls.append(1)
            return original(*args,**kwargs)
        monkeypatch.setattr(values,'query',counted)
        assert timepoint._metrics_at(database,run,maps.METRICS,t)==expected
        assert len(calls)==1
        assert timepoint._metrics_at(database,run,maps.METRICS,t)==expected
        assert len(calls)==(1 if values.file_of(store.db,database,run) else 2)
        assert timepoint._metrics_at(database,run,maps.METRICS,t-1)=={metric:{} for metric in maps.METRICS}
        assert timepoint._metrics_at(database,None,maps.METRICS,t)=={metric:{} for metric in maps.METRICS}
    finally:
        store.close()


def test_browser_revalidates_both_map_resources(api, tmp_path, monkeypatch):
    monkeypatch.setenv("OA_MAP_DIR", str(tmp_path))
    file = tmp_path / "plant.svg"
    file.write_text(SVG)
    for suffix in (".svg", "/match"):
        url = "/api/simulation/maps/plant" + suffix
        response = api.get(url)
        check = {"If-None-Match": response.headers["etag"]}
        assert api.get(url, headers=check).status_code == 304
        file.write_text(file.read_text().replace("Line_L0", "Removed_Line"))
        updated = api.get(url, headers=check)
        assert updated.status_code == 200 and updated.headers["etag"] != response.headers["etag"]
        file.write_text(SVG)


def test_display_reuses_only_the_current_map_layout(api, database, tmp_path, monkeypatch):
    monkeypatch.setenv("OA_MAP_DIR", str(tmp_path))
    file = tmp_path / "plant.svg"
    file.write_text(SVG)
    store = ScenarioStore(database)
    try:
        scenario = store.db.execute("SELECT id FROM pf_scenarios LIMIT 1").fetchone()[0]
        times = [r[0] for r in store.db.execute("SELECT DISTINCT t FROM pf_run_times ORDER BY t LIMIT 2")]
    finally:
        store.close()
    url = "/api/simulation/maps/plant/values"

    def fetch(t, **options):
        response = api.get(url, params={"scenario": scenario, "t": t, **options})
        response.raise_for_status()
        return response.json()

    first = fetch(times[0], display=True)
    full = fetch(times[0])
    assert first == {**{k: v for k, v in full.items() if k != "r"}, "layout": first["layout"]}
    for t in [times[1], times[0] - 1]:
        next_hour = fetch(t, display=True, known_layout=first["layout"])
        assert next_hour == {**{k: v for k, v in fetch(t).items() if k not in ("r", "m", "lo", "up")},
                             "layout": first["layout"]}
    assert next_hour["v"] == [None, None]
    file.write_text(SVG.replace("North_Busbar_B0", "no_match"))
    updated = fetch(times[0], display=True, known_layout=first["layout"])
    assert updated["layout"] != first["layout"]
    assert updated["m"] == [0] and updated["v"] == full["v"][:1]


def test_uuid_mapping_import_uses_explicit_ids_and_preserves_the_previous_result_on_error(api, database, monkeypatch, tmp_path):
    import csv
    import io

    monkeypatch.setenv("OA_MAP_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "ALLOW_DB_SWITCH", True)
    one = "_550e8400-e29b-41d4-a716-446655440000"
    two = "_550e8400-e29b-41d4-a716-446655440001"
    three = "_550e8400-e29b-41d4-a716-446655440002"
    svg = (f'<svg><g id="Leitungen_380"><g id="LK1"><g id="{one}"><path id="Trasse"/></g>'
           f'<path id="{two}"/><path id="{three}"/></g></g></svg>')
    (tmp_path / "uuid-plan.svg").write_text(svg)
    (tmp_path / "anderer-plan.svg").write_text(svg)
    url = "/api/simulation/maps/uuid-plan"
    store = ScenarioStore(database)
    try:
        scenario, analysis = store.db.execute("SELECT id,analysis_id FROM pf_scenarios LIMIT 1").fetchone()
        t = store.db.execute("SELECT MIN(t) FROM pf_run_times").fetchone()[0]
    finally:
        store.close()
    params = {"analysis": analysis}
    target = next(r["element_id"] for r in csv.DictReader(io.StringIO(
        api.get(url + "/mapping.csv", params={**params, "catalogue": True}).text.lstrip("\ufeff"))) if r["name"] == "Line L0")
    empty = api.get(url + "/match", params=params)
    assert empty.json()["unmatched_layers"] == [one, two, three]
    assert empty.json()["uuid_layers"] == 3
    def submit(rows):
        return api.post(url + "/mapping", params=params, json={"content": "figma_id;element_id\n" + rows})
    assert submit(f"{one};{target}\n{two};{target}\n{three};").json() == {"assigned": 2}
    matched = api.get(url + "/match", params=params, headers={"If-None-Match": empty.headers["etag"]})
    assert matched.status_code == 200
    assert matched.json()["layers"] == {one: 0, two: 0}
    assert matched.json()["elements"][0][0] == target
    hour = api.get(url + "/values", params={"scenario": scenario, "t": t}).json()
    assert len(hour["v"]) == 1 and hour["v"][0] is not None
    assert submit(f"{three};{target}\n{one};missing").status_code == 422
    assert submit(f"{three};{target}\n{three};{target}").status_code == 422
    assert submit(f"Trasse;{target}").status_code == 422
    assert api.get(url + "/match").json()["unmatched_layers"] == [three]
    assert api.get("/api/simulation/maps/anderer-plan/match").json()["unmatched_layers"] == [one, two, three]
    assert f"{one},{target}" in api.get(url + "/mapping.csv").text
    monkeypatch.setattr(settings, "ALLOW_DB_SWITCH", False)
    assert submit(f"{three};{target}").status_code == 403


def test_uuid_discovery_excludes_definitions_and_keeps_legacy_objects():
    layer = "_550e8400e29b41d4a716446655440000"
    svg = (f'<svg><defs><path id="{layer}"/></defs><g id="Elements"><path id="Line_L0"/>'
           f'<g id="LK1"><path id="{layer}"/></g></g></svg>')
    assert maps.element_layers(svg) == ["Line_L0", layer]
    with pytest.raises(ValueError, match="Doppelte Figma-ID"):
        maps.element_layers(svg.replace("</svg>", f'<g id="{layer}"/></svg>'))


# -- Optional mapping CSV next to the SVG ---------------------------------------------------------------------

U = [f"_550e8400-e29b-41d4-a716-4466554400{i:02d}" for i in range(6)]
UUID_SVG = ('<svg viewBox="0 0 10 10"><g id="Netz"><g id="LK1">' + "".join(f'<path id="{u}" d="M0 0L1 1"/>' for u in U)
            + '</g><text id="Legende">Legende</text></g></svg>')


def _analysis(database):
    store = ScenarioStore(str(database))
    try:
        scenario, analysis = store.db.execute("SELECT id, analysis_id FROM pf_scenarios LIMIT 1").fetchone()
        t = store.db.execute("SELECT MIN(t) FROM pf_run_times").fetchone()[0]
        ids = dict(store.db.execute("SELECT name, element_id FROM gl_elements WHERE assessment_id=?", (analysis,)).fetchall())
    finally:
        store.close()
    return scenario, analysis, t, ids


def _match(database, name, analysis):
    store = ScenarioStore(str(database))
    try:
        return maps.match(store.db, name, analysis)
    finally:
        store.close()


def test_svg_alone_is_shown_without_database_mapping_or_results(tmp_path, monkeypatch):
    empty = tmp_path / "leer.sqlite3"
    ScenarioStore(str(empty)).close()  # what the server opens when no results database was chosen
    maps_dir = tmp_path / "maps"
    maps_dir.mkdir()
    (maps_dir / "nord.svg").write_text(UUID_SVG)
    (maps_dir / "flat.svg").write_text('<svg viewBox="0 0 1 1"><path d="M0 0L1 1"/></svg>')
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(empty))
    monkeypatch.delenv("OA_MAP_DIR", raising=False)
    from app.main import app
    with TestClient(app) as client:
        assert [m["name"] for m in client.get("/api/simulation/maps").json()["maps"]] == ["flat", "nord"]
        assert client.get("/api/simulation/maps/nord.svg").status_code == 200
        match = client.get("/api/simulation/maps/nord/match").json()
        assert match["counts"]["layers"] == 6 and match["counts"]["matched"] == 0 and match["elements"] == []
        assert match["mapping"]["verifiable"] is False and match["mapping"]["file"]["state"] == "absent"
        assert client.get("/api/simulation/maps/flat/match").json()["counts"] == {
            "layers": 0, "matched": 0, "elements": 0, "elements_without_layer": 0}
        # A CSV that cannot be checked against a PowerFactory catalogue assigns nothing.
        (maps_dir / "nord.mapping.csv").write_text(f"figma_id,element_id\n{U[0]},abc\n")
        unchecked = client.get("/api/simulation/maps/nord/match").json()
        assert unchecked["counts"]["matched"] == 0 and unchecked["mapping"]["file"]["unverified"] == 1


def test_mapping_csv_is_found_by_name_checked_and_applied_without_restart(database, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(database))
    monkeypatch.setenv("OA_MAP_DIR", str(tmp_path))
    (tmp_path / "nord.svg").write_text(UUID_SVG)
    scenario, analysis, t, ids = _analysis(database)
    line, bus = ids["Line L0"], ids["Busbar B0"]
    csv_file = tmp_path / "nord.mapping.csv"

    plain = _match(database, "nord", analysis)
    assert plain["counts"]["matched"] == 0 and plain["mapping"]["file"]["state"] == "absent"

    # Added later: BOM, semicolon, blank lines, an empty target, two drawings of one line.
    csv_file.write_text(f"\ufeffFigma_ID;element_id\n{U[0]};{line}\n\n{U[1]};{line}\n{U[2]};{bus}\n{U[3]};\n",
                        encoding="utf-8")
    added = _match(database, "nord", analysis)
    assert added["counts"]["matched"] == 3
    assert {layer: added["elements"][i][0] for layer, i in added["layers"].items()} == {U[0]: line, U[1]: line, U[2]: bus}
    assert len(added["elements"]) == 2 and added["unmatched_layers"] == U[3:]
    assert added["mapping"]["file"] | {"issues": None} == {
        "file": "nord.mapping.csv", "state": "read", "error": None, "lines": 4, "empty": 1, "applied": 3,
        "unverified": 0, "issues": None}
    store = ScenarioStore(str(database))
    try:
        values = maps.values(store, "nord", scenario, t)
    finally:
        store.close()
    assert len(values["v"]) == 2  # one value per assigned element; unassigned objects are not queried

    # Invalid, contradictory and repeated lines: reported, never applied, never guessed.
    csv_file.write_text("element_id,figma_id,comment\n"
                        f"{line},{U[0]},ok\n{line},{U[0]},again\nmissing-id,{U[1]},x\n{line},_unknown,x\n"
                        f"{line},{U[2]},a\n{bus},{U[2]},b\n{line}\n")
    checked = _match(database, "nord", analysis)
    issues = checked["mapping"]["file"]["issues"]
    assert checked["layers"].keys() == {U[0]}
    assert issues["duplicate"] == [{"figma_id": U[0], "lines": [2, 3], "element_id": line}]
    assert issues["unknown_element"] == [{"line": 4, "figma_id": U[1], "element_id": "missing-id"}]
    assert issues["unknown_figma"] == [{"line": 5, "figma_id": "_unknown"}]
    assert issues["conflicting"] == [{"figma_id": U[2], "lines": [6, 7], "element_ids": sorted([line, bus])}]
    assert issues["malformed"] == [{"line": 8}]

    # Removed: the map falls back to what is stored; an unreadable file changes nothing either.
    csv_file.unlink()
    assert _match(database, "nord", analysis)["counts"]["matched"] == 0
    csv_file.write_text("id;target\nx;y\n")
    broken = _match(database, "nord", analysis)
    assert broken["mapping"]["file"]["state"] == "invalid" and broken["counts"]["matched"] == 0
    csv_file.write_bytes(b"figma_id,element_id\n\xff\xfe,x\n")
    assert _match(database, "nord", analysis)["mapping"]["file"]["error"] == "Die Datei ist nicht UTF-8-kodiert."


def test_mapping_csv_wins_over_stored_links_per_object_and_reports_it(api, database, tmp_path, monkeypatch):
    monkeypatch.setenv("OA_MAP_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "ALLOW_DB_SWITCH", True)
    (tmp_path / "sued.svg").write_text(UUID_SVG)
    _scenario, analysis, _t, ids = _analysis(database)
    line, bus = ids["Line L0"], ids["Busbar B0"]
    url = "/api/simulation/maps/sued"
    params = {"analysis": analysis}
    imported = api.post(url + "/mapping", params=params, json={"content": f"figma_id,element_id\n{U[0]},{line}\n{U[1]},{line}\n"})
    assert imported.json() == {"assigned": 2}
    # A faulty import is rejected as a whole and leaves the stored links intact.
    assert api.post(url + "/mapping", params=params,
                    json={"content": f"figma_id,element_id\n{U[0]},{bus}\n{U[1]},missing\n"}).status_code == 422
    (tmp_path / "sued.mapping.csv").write_text(f"figma_id,element_id\n{U[1]},{bus}\n{U[2]},{bus}\n{U[0]},\n")
    result = api.get(url + "/match", params=params).json()
    assigned = {layer: result["elements"][i][0] for layer, i in result["layers"].items()}
    # U0: no statement in the file, stored link stays; U1: the file wins; U2: only in the file.
    assert assigned == {U[0]: line, U[1]: bus, U[2]: bus}
    assert result["mapping"]["overridden"] == [{"figma_id": U[1], "stored": line, "file": bus}]
    assert result["mapping"]["stored"] == 2
    template = api.get(url + "/mapping.csv", params=params).text
    assert f"{U[1]},{bus}" in template and f"{U[0]},{line}" in template and f"{U[5]}," in template


def test_objects_drawn_twice_stay_visible_but_are_never_assigned(database, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(database))
    monkeypatch.setenv("OA_MAP_DIR", str(tmp_path))
    _scenario, analysis, _t, ids = _analysis(database)
    (tmp_path / "doppelt.svg").write_text(UUID_SVG.replace("</svg>", f'<path id="{U[0]}"/></svg>'))
    (tmp_path / "doppelt.mapping.csv").write_text(f"figma_id,element_id\n{U[0]},{ids['Line L0']}\n{U[1]},{ids['Line L0']}\n")
    result = _match(database, "doppelt", analysis)
    assert result["duplicate_layers"] == [U[0]] and result["counts"]["layers"] == 5
    assert result["layers"].keys() == {U[1]}
    assert result["mapping"]["file"]["issues"]["unknown_figma"] == [{"line": 2, "figma_id": U[0]}]


def test_large_maps_with_a_mapping_csv_stay_complete(database, tmp_path, monkeypatch):
    import time

    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(database))
    monkeypatch.setenv("OA_MAP_DIR", str(tmp_path))
    _scenario, analysis, _t, ids = _analysis(database)
    many = [f"_{i:032x}" for i in range(30_000)]
    (tmp_path / "gross.svg").write_text("<svg>" + "".join(f'<path id="{u}" d="M0 0L1 1"/>' for u in many) + "</svg>")
    targets = sorted(ids.values())
    (tmp_path / "gross.mapping.csv").write_text(
        "figma_id;element_id\n" + "".join(f"{u};{targets[i % len(targets)]}\n" for i, u in enumerate(many[:20_000])))
    started = time.perf_counter()
    result = _match(database, "gross", analysis)
    assert time.perf_counter() - started < 10
    assert result["counts"]["layers"] == 30_000 and result["counts"]["matched"] == 20_000
    assert len(result["unmatched_layers"]) == 10_000 and len(result["elements"]) == len(targets)
