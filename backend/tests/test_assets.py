"""Durable equipment identity across analyses (D001)."""

import sqlite3

import pytest

from app.simulation import assets
from app.simulation.store import ScenarioStore


@pytest.fixture
def store(tmp_path):
    found = ScenarioStore(str(tmp_path / 'assets.sqlite3'))
    yield found
    found.close()


def analysis(db, identifier, created, elements):
    """One analysis with elements {element_id: mrid}."""
    with db:
        db.execute('INSERT INTO gl_assessments (id,native_run_id,project,study_case,engine_version,created_at,settings,'
                   "configuration,mode) VALUES (?,?,'p','s','1',?,'{}','{}','calculated')", (identifier, identifier, created))
        db.executemany("INSERT INTO gl_elements VALUES (?,?,?,'ElmLne',?,'G',110,?)",
                       ((identifier, element, 'same name', element, mrid) for element, mrid in elements.items()))
        return assets.assign(db, identifier)


def links(db, identifier):
    return {r[0]: (r[1], r[2]) for r in db.execute(
        'SELECT element_id, asset_id, match FROM gl_element_assets WHERE assessment_id=?', (identifier,))}


def test_a_renamed_element_stays_the_same_asset_when_its_mrid_is_the_same(store):
    assert analysis(store.db, 'a', '2026-01-01', {'old-path': '_m1'}) == {'new': 1}
    assert analysis(store.db, 'b', '2026-02-01', {'new-path': '_m1'}) == {'mrid': 1}
    assert links(store.db, 'a')['old-path'][0] == links(store.db, 'b')['new-path'][0]


def test_without_an_mrid_the_same_path_matches_but_is_marked_as_unconfirmed(store):
    analysis(store.db, 'a', '2026-01-01', {'path': None})
    assert analysis(store.db, 'b', '2026-02-01', {'path': None, 'other': None}) == {'element': 1, 'new': 1}
    assert links(store.db, 'a')['path'][0] == links(store.db, 'b')['path'][0]
    # Names are never used: every element above has the same name.
    assert store.db.execute('SELECT COUNT(*) FROM gl_assets').fetchone()[0] == 2


def test_another_mrid_at_the_same_path_is_another_piece_of_equipment(store):
    analysis(store.db, 'a', '2026-01-01', {'path': '_m1'})
    assert analysis(store.db, 'b', '2026-02-01', {'path': '_m2'}) == {'new': 1}
    assert links(store.db, 'a')['path'][0] != links(store.db, 'b')['path'][0]


def test_an_mrid_that_appears_later_is_adopted_by_the_asset_of_the_path(store):
    analysis(store.db, 'a', '2026-01-01', {'path': None})
    assert analysis(store.db, 'b', '2026-02-01', {'path': '_m1'}) == {'element': 1}
    assert analysis(store.db, 'c', '2026-03-01', {'moved': '_m1'}) == {'mrid': 1}
    assert len({links(store.db, x)[e][0] for x, e in (('a', 'path'), ('b', 'path'), ('c', 'moved'))}) == 1


def test_an_mrid_shared_by_two_elements_is_not_used(store):
    assert analysis(store.db, 'a', '2026-01-01', {'one': '_m', 'two': '_m'}) == {'ambiguous': 2}
    found = links(store.db, 'a')
    assert found['one'][0] != found['two'][0]
    assert store.db.execute('SELECT COUNT(*) FROM gl_assets WHERE mrid IS NOT NULL').fetchone()[0] == 0


def test_a_path_taken_over_by_a_moved_element_does_not_steal_the_asset(store):
    analysis(store.db, 'a', '2026-01-01', {'path': '_m1'})
    # The old object moved away and a new object without an mRID took its path.
    analysis(store.db, 'b', '2026-02-01', {'path': None, 'elsewhere': '_m1'})
    found = links(store.db, 'b')
    assert found['elsewhere'] == (links(store.db, 'a')['path'][0], 'mrid')
    assert found['path'][0] != found['elsewhere'][0] and found['path'][1] == 'new'


def test_assigning_again_changes_nothing_and_older_analyses_are_left_alone(store):
    with store.db:
        store.db.execute('INSERT INTO gl_assessments (id,native_run_id,project,study_case,engine_version,created_at,settings,'
                         "configuration,mode) VALUES ('old','o','p','s','1','2025-01-01','{}','{}','calculated')")
        store.db.execute("INSERT INTO gl_elements VALUES ('old','path','n','ElmLne','path','G',110,NULL)")
    analysis(store.db, 'a', '2026-01-01', {'path': None})
    with store.db:
        assert assets.assign(store.db, 'a') == {}
    assert links(store.db, 'old') == {}
    with pytest.raises(sqlite3.IntegrityError):
        store.db.execute("INSERT INTO gl_element_assets VALUES ('a','path','missing','new')")
    with pytest.raises(ValueError):
        assets.assign(store.db, 'unknown')
