"""Consistency check of a results database (D007)."""

import json
import sqlite3
import stat
import sys
from pathlib import Path

import pytest

from app.simulation import integrity, values
from tests import large_dataset

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import check_database


@pytest.fixture
def database(tmp_path):
    path = tmp_path / 'checked.sqlite3'
    large_dataset.build(path, branches=6, cases=1, contingencies=2, window=12)
    return path


def titles(found, severity):
    return {item['title'] for item in found[severity]}


def value_file(database):
    file = sorted(f for f in values.folder(database).glob('*.parquet') if f.name.count('.') == 1)[0]
    file.chmod(stat.S_IRUSR | stat.S_IWUSR)
    return file


def test_a_fresh_import_has_no_findings_and_every_element_has_an_asset(database, capsys):
    found = integrity.check(database)
    assert found['errors'] == [] and found['warnings'] == [], found
    with sqlite3.connect(database) as db:
        assert db.execute('SELECT COUNT(*) FROM element_assets').fetchone() == db.execute('SELECT COUNT(*) FROM elements').fetchone()
    assert check_database.main([str(database)]) == 0
    assert 'errors: 0' in capsys.readouterr().out


def test_dangling_references_are_errors_with_examples(database, capsys):
    with sqlite3.connect(database) as db:
        db.execute("UPDATE assessment_results SET analysis_run_id='gone' WHERE analysis_run_id IS NOT NULL")
        db.execute("INSERT INTO n1_columns (result_id,column_id,metric,violation_times,violations) VALUES ('gone',1,'loading',0,0)")
    found = integrity.check(database)
    assert {'assessment_results.analysis_run_id without run', 'n1_columns without column'} <= titles(found, 'errors')
    assert all(item['count'] >= 1 and item['examples'] for item in found['errors'])
    assert check_database.main([str(database), '--json']) == 1
    assert json.loads(capsys.readouterr().out)['errors']


def test_a_changed_value_file_is_found_by_its_checksum(database):
    file = value_file(database)
    data = bytearray(file.read_bytes())
    data[len(data) // 2] ^= 0xFF
    file.write_bytes(bytes(data))
    assert 'value file was changed (checksum)' in titles(integrity.check(database), 'errors')
    assert 'value file was changed (checksum)' not in titles(integrity.check(database, checksums=False), 'errors')


def test_missing_and_left_over_value_files(database):
    value_file(database).unlink()
    (values.folder(database) / 'left-over.parquet').write_bytes(b'x')
    found = integrity.check(database)
    assert 'value file missing' in titles(found, 'errors')
    assert 'files in the values folder that no run or n-1 result refers to' in titles(found, 'warnings')


def test_the_check_writes_nothing_and_explains_unreadable_files(tmp_path, database):
    before = database.stat().st_mtime_ns
    integrity.check(database)
    assert database.stat().st_mtime_ns == before
    broken = tmp_path / 'broken.sqlite3'
    broken.write_bytes(b'not a database' * 100)
    assert titles(integrity.check(broken), 'errors') == {'database cannot be read'}
    assert titles(integrity.check(tmp_path / 'none.sqlite3'), 'errors') == {'database file missing'}
