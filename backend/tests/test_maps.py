"""Network maps: SVG exported from Figma, layers matched to the elements of an analysis."""

import pytest
from fastapi.testclient import TestClient

from app.simulation import across, maps, settings, timepoint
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
    _name_csv(path, path.parent / "maps" / "plant.svg")
    return path


def _name_csv(database, svg_path):
    """The mapping CSV of a test map from its layer names (only the CSV assigns map objects)."""
    store = ScenarioStore(str(database))
    try:
        return maps.write_name_mapping(store.db, svg_path)
    finally:
        store.close()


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


def test_legacy_layers_are_assigned_only_by_the_csv_and_names_are_template_suggestions(database, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(database))
    monkeypatch.setenv("OA_MAP_DIR", str(tmp_path))
    (tmp_path / "plant.svg").write_text(SVG)
    store = ScenarioStore(str(database))
    try:
        names = dict(store.db.execute("SELECT element_id, name FROM gl_elements").fetchall())
        analysis = across.resolve_analysis(store.db)
        # Without the CSV nothing is assigned, although the layer names match PowerFactory names.
        assert maps.match(store.db, "plant")["counts"]["matched"] == 0
        template = dict(list(maps.mapping_rows(store.db, "plant", analysis))[1:])
        assert {layer: names.get(target) for layer, target in template.items()} == {
            "Line_L0": "Line L0", "Line_L0_2": "Line L0", "North_Busbar_B0": "Busbar B0", "Old_line_removed": None}
        assert maps.write_name_mapping(store.db, tmp_path / "plant.svg") == 3
        result = maps.match(store.db, "plant")
    finally:
        store.close()
    assert {layer: names[result["elements"][i][0]] for layer, i in result["layers"].items()} == {
        "Line_L0": "Line L0", "Line_L0_2": "Line L0", "North_Busbar_B0": "Busbar B0"}
    assert result["unmatched_layers"] == ["Old_line_removed"]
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
    _name_csv(database, file)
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
    # The busbar's object disappears from the drawing: its CSV line no longer applies, the layout changes.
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


def test_only_the_csv_assigns_and_the_dashboard_import_writes_it(api, database, tmp_path, monkeypatch):
    monkeypatch.setenv("OA_MAP_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "ALLOW_DB_SWITCH", True)
    (tmp_path / "sued.svg").write_text(UUID_SVG)
    _scenario, analysis, _t, ids = _analysis(database)
    line, bus = ids["Line L0"], ids["Busbar B0"]
    url = "/api/simulation/maps/sued"
    params = {"analysis": analysis}
    csv_file = tmp_path / "sued.mapping.csv"
    # A link stored by an earlier version of the import is not applied; the template offers it for review.
    store = ScenarioStore(str(database))
    try:
        store.db.execute("INSERT INTO map_element_links(map_id, figma_id, element_id) VALUES('sued', ?, ?)", (U[5], bus))
        store.db.commit()
    finally:
        store.close()
    legacy = api.get(url + "/match", params=params).json()
    assert legacy["counts"]["matched"] == 0 and legacy["mapping"]["stored"] == 1
    assert f"{U[5]},{bus}" in api.get(url + "/mapping.csv", params=params).text

    # The import writes the CSV next to the SVG.
    assert api.post(url + "/mapping", params=params,
                    json={"content": f"figma_id,element_id\n{U[0]},{line}\n{U[1]},{line}\n"}).json() == {"assigned": 2}
    assert csv_file.read_bytes() == f"figma_id,element_id\r\n{U[0]},{line}\r\n{U[1]},{line}\r\n".encode()
    # A second import merges; an empty element_id keeps the current assignment.
    assert api.post(url + "/mapping", params=params,
                    json={"content": f"figma_id;element_id\n{U[1]};{bus}\n{U[2]};{bus}\n{U[0]};\n"}).json() == {"assigned": 2}
    result = api.get(url + "/match", params=params).json()
    assert {layer: result["elements"][i][0] for layer, i in result["layers"].items()} == {U[0]: line, U[1]: bus, U[2]: bus}
    before = csv_file.read_bytes()
    # A faulty import is rejected as a whole and leaves the file untouched.
    assert api.post(url + "/mapping", params=params,
                    json={"content": f"figma_id,element_id\n{U[3]},{bus}\n{U[4]},missing\n"}).status_code == 422
    assert csv_file.read_bytes() == before
    # A file with errors is never overwritten by an import.
    csv_file.write_text(f"figma_id,element_id\n{U[0]},{line}\n{U[0]},{bus}\n")
    refused = api.post(url + "/mapping", params=params, json={"content": f"figma_id,element_id\n{U[3]},{bus}\n"})
    assert refused.status_code == 422 and "enthält Fehler" in refused.json()["detail"]
    assert csv_file.read_text() == f"figma_id,element_id\n{U[0]},{line}\n{U[0]},{bus}\n"
    assert not list(tmp_path.glob(".*.tmp"))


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


@pytest.mark.parametrize("problem", ["missing", "not_a_database", "unreachable_folder"])
def test_svg_map_needs_no_reachable_database(tmp_path, monkeypatch, problem):
    maps_dir = tmp_path / "maps"
    maps_dir.mkdir()
    (maps_dir / "nord.svg").write_text(UUID_SVG)
    (maps_dir / "nord.mapping.csv").write_text(f"figma_id,element_id\n{U[0]},abc\n")
    if problem == "missing":
        database = tmp_path / "fehlt.sqlite3"
    elif problem == "not_a_database":
        database = tmp_path / "kaputt.sqlite3"
        database.write_bytes(b"this is not an SQLite file" * 100)
    else:
        blocker = tmp_path / "datei"
        blocker.write_text("x")  # a file where the database folder should be: nothing can be created there
        database = blocker / "db" / "x.sqlite3"
    monkeypatch.setattr(settings, "ANALYSIS_DB_PATH", str(database))
    monkeypatch.setenv("OA_MAP_DIR", str(maps_dir))
    from app.main import app
    with TestClient(app, raise_server_exceptions=False) as client:
        assert [m["name"] for m in client.get("/api/simulation/maps").json()["maps"]] == ["nord"]
        assert client.get("/api/simulation/maps/nord.svg").status_code == 200
        match = client.get("/api/simulation/maps/nord/match")
        assert match.status_code == 200, match.text
        body = match.json()
        assert body["counts"]["layers"] == 6 and body["counts"]["matched"] == 0
        # A missing file is created empty when the server starts; a broken or unreachable one stays closed.
        assert body["mapping"]["database"] is (problem == "missing") and body["mapping"]["verifiable"] is False
        assert body["mapping"]["file"]["unverified"] == 1


def test_map_values_name_scenarios_without_time_series(api, database, tmp_path, monkeypatch):
    monkeypatch.setenv("OA_MAP_DIR", str(tmp_path))
    (tmp_path / "nord.svg").write_text(UUID_SVG)
    store = ScenarioStore(str(database))
    try:
        row = dict(store.db.execute("SELECT * FROM pf_scenarios LIMIT 1").fetchone())
        job = dict(store.db.execute("SELECT * FROM pf_jobs WHERE id=?", (row["id"],)).fetchone())
        row["id"] = job["id"] = "n1-only-case"
        store.db.execute("INSERT INTO pf_jobs({}) VALUES({})".format(",".join(job), ",".join("?" * len(job))), tuple(job.values()))
        store.db.execute("INSERT INTO pf_scenarios({}) VALUES({})".format(",".join(row), ",".join("?" * len(row))), tuple(row.values()))
        store.db.commit()
        t = store.db.execute("SELECT MIN(t) FROM pf_run_times").fetchone()[0]
        response = api.get("/api/simulation/maps/nord/values", params={"scenario": "n1-only-case", "t": t, "display": True})
        assert response.status_code == 409 and "no QDS time series" in response.json()["detail"]
        assert api.get("/api/simulation/maps/nord/values", params={"scenario": "missing", "t": t}).status_code == 404
    finally:
        store.db.execute("DELETE FROM pf_scenarios WHERE id='n1-only-case'")
        store.db.execute("DELETE FROM pf_jobs WHERE id='n1-only-case'")
        store.db.commit()
        store.close()
