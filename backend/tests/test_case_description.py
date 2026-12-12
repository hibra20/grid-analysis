"""The free text of a case in the scenario index: present when stored, None otherwise, never an error."""

import json

import pytest

from app.simulation import across
from app.simulation.store import ScenarioStore
from tests.qds_fixture import create_dummy_database


@pytest.fixture
def store(tmp_path):
    store = ScenarioStore(str(create_dummy_database(tmp_path / "demo.sqlite3")))
    yield store
    store.close()


def describe(store, scenario_id, value):
    payload = json.loads(store.db.execute("SELECT payload FROM pf_scenario_provenance WHERE scenario_id=?", (scenario_id,)).fetchone()[0])
    payload["description"] = value
    with store.db:
        store.db.execute("UPDATE pf_scenario_provenance SET payload=? WHERE scenario_id=?", (json.dumps(payload), scenario_id))


def test_a_file_without_descriptions_lists_none_and_keeps_every_other_field(store):
    index = across.scenario_index(store)
    assert len(index["scenarios"]) == 8
    assert all(s["description"] is None for s in index["scenarios"])
    assert all(s["description"] is None for s in store.overview()["scenarios"])
    assert {"id", "name", "outages", "status", "quality"} <= set(index["scenarios"][0])


def test_a_stored_description_is_listed_for_its_scenario_only(store):
    first, second = (s["id"] for s in across.scenario_index(store)["scenarios"][:2])
    describe(store, first, "  Planned maintenance of the north tie.\nSecond line.  ")
    by_id = {s["id"]: s["description"] for s in across.scenario_index(store)["scenarios"]}
    assert by_id[first] == "Planned maintenance of the north tie.\nSecond line."
    assert by_id[second] is None
    assert {s["id"]: s["description"] for s in store.overview()["scenarios"]}[first] == "Planned maintenance of the north tie.\nSecond line."


@pytest.mark.parametrize("value", ["", "   \n", None, 7, ["x"]])
def test_an_empty_or_malformed_description_reads_as_none(store, value):
    first = across.scenario_index(store)["scenarios"][0]["id"]
    describe(store, first, value)
    assert across.scenario_index(store)["scenarios"][0]["description"] is None
