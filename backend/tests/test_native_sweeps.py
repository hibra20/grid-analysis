"""n-1 results as PowerFactory 2026 writes them: a base case in row 0, a repeated last row, a convergence flag."""

from contextlib import closing

import pytest

from app.simulation import gridlens_store as raw
from app.simulation import sweeps, values
from app.simulation.store import ScenarioStore
from outage_assessment.app import run
from outage_assessment.gui import window
from tests import earlier_cells, large_dataset
from tests.gridlens_fixture import PERIOD_START, PFObject
from tests.test_gridlens_dashboard import Sweep, bridge, native  # noqa: F401  (native is a fixture)

UNWRITTEN = (3, 0.0)


class NativeSub(PFObject):
    """One study time: columns c:loading of a line and b:inoconv of the command.

    `rows` = [(contingency or None for the base case, loading cell, flag)]. PowerFactory repeats the last contingency
    in a trailing row; `trailing` switches that off.
    """

    def __init__(self, moment, rows, base=0, trailing=True):
        super().__init__('sub', 'ElmRes', cnttime=moment)
        self.line, self.command = PFObject('Line A', 'ElmLne'), PFObject('CA', 'ComSimoutage')
        self.rows = [(None, UNWRITTEN, base)] + list(rows)
        if trailing:
            self.rows.append((self.rows[-1][0], UNWRITTEN, self.rows[-1][2]))

    def Load(self):
        pass

    def Release(self):
        pass

    def GetNumberOfRows(self):
        return len(self.rows)

    def GetNumberOfColumns(self):
        return 2

    def GetObject(self, column):
        return self.command if column else self.line

    def GetVariable(self, column):
        return 'b:inoconv' if column else 'c:loading'

    def GetUnit(self, column):
        return '' if column else '%'

    def GetObjectValue(self, row, *_column):
        return 0, self.rows[row][0]

    def GetValue(self, row, column):
        return (0, self.rows[row][2]) if column else self.rows[row][1]


def run_with(native, monkeypatch, entry, kind='n-1'):
    """The stored n-1 result of a run whose contingency analysis returned `entry`."""
    app, path = native
    original = window.run_case_manager

    def gui(*args, **kwargs):
        config = original(*args, **kwargs)
        config['assessments'] = ['n-0', kind]
        return config
    monkeypatch.setattr(window, 'run_case_manager', gui)
    monkeypatch.setattr(run, 'calculate_n1', lambda *a, **k: {'C1': dict({'status': 'CALCULATED', 'kind': kind,
                                                                         'scenario': None}, **entry)})
    return path, bridge.run_assessment(app, path)['assessment_id']


def result_of(store, assessment, kind='n-1'):
    return next(row for row in raw.assessment(store.db, assessment)['results'] if row['kind'] == kind)


@pytest.fixture
def faults():
    return [PFObject(name, 'ComOutage') for name in ('Fault A', 'Fault B', 'Fault C')]


def test_the_base_case_and_the_repeated_last_row_are_no_contingencies(native, monkeypatch, faults):
    a, b, c = faults
    times = [PERIOD_START, PERIOD_START + 900]
    sweep = Sweep([NativeSub(t, [(a, (0, 101.0), 0), (b, UNWRITTEN, 0), (c, (0, 120.0), 0)]) for t in times])
    path, assessment = run_with(native, monkeypatch, {'reference': {'kept': sweep, 'window_times': times}})
    with closing(ScenarioStore(path)) as store:
        result = result_of(store, assessment)
        assert (result['status'], result['metadata']['unresolved_rows']) == ('completed', 0)
        pairs = raw.n1_pairs(store.db, assessment + '-C1', kind='n-1')['pairs']
        assert {pair['contingency']: pair['post'] for pair in pairs} == {'Fault A': 101.0, 'Fault C': 120.0}


def test_cases_that_share_one_calculation_both_get_its_values(native, monkeypatch, faults):
    app, path = native
    sweep = Sweep([NativeSub(PERIOD_START, [(faults[0], (0, 101.0), 0), (faults[1], UNWRITTEN, 0)])])
    shared = {'status': 'CALCULATED', 'kind': 'n-1', 'scenario': None, 'reference': {'kept': sweep, 'window_times': [PERIOD_START]}}
    original = window.run_case_manager

    def gui(*args, **kwargs):
        config = original(*args, **kwargs)
        config['cases'].append(dict(config['cases'][0], id='C2', name='The same outages'))
        config['assessments'] = ['n-0', 'n-1']
        return config
    monkeypatch.setattr(window, 'run_case_manager', gui)
    monkeypatch.setattr(run, 'calculate_n1', lambda *a, **k: {'C1': shared, 'C2': shared})
    assessment = bridge.run_assessment(app, path)['assessment_id']
    with closing(ScenarioStore(path)) as store:
        for case in ('C1', 'C2'):
            pairs = raw.n1_pairs(store.db, f'{assessment}-{case}', kind='n-1')['pairs']
            assert [(pair['contingency'], pair['post']) for pair in pairs] == [('Fault A', 101.0)]


def test_a_contingency_that_did_not_converge_is_not_inside_the_limits(native, monkeypatch, faults):
    a, b, _c = faults
    sweep = Sweep([NativeSub(PERIOD_START, [(a, UNWRITTEN, 0), (b, UNWRITTEN, 1)])])
    path, assessment = run_with(native, monkeypatch, {'reference': {'kept': sweep, 'window_times': [PERIOD_START]}})
    with closing(ScenarioStore(path)) as store:
        result = result_of(store, assessment)
        states = {row['name']: raw.series(store.db, result['id'], 0, row['id'])[0]['state']
                  for row in raw.contingencies(store.db, result['id'])}
        assert states == {'Fault A': 'not_recorded', 'Fault B': 'not_converged'}
        assert result['status'] == 'incomplete'


def test_a_repeated_contingency_takes_the_values_of_the_repetition(native, monkeypatch, faults):
    a, b, _c = faults
    first = Sweep([NativeSub(PERIOD_START, [(a, (0, 90.0), 0), (b, UNWRITTEN, 1)])])
    again = Sweep([NativeSub(PERIOD_START, [(b, (0, 131.0), 0)])])
    path, assessment = run_with(native, monkeypatch, {'reference': {
        'kept': first, 'window_times': [PERIOD_START], 'retry': {'kept': again, 'window_times': [PERIOD_START]}}})
    with closing(ScenarioStore(path)) as store:
        result = result_of(store, assessment)
        assert (result['status'], result['metadata']['not_converged_loadflows']) == ('completed', 0)
        assert [len(names) for names in result['metadata']['retried'].values()] == [1]
        [pair] = raw.n1_pairs(store.db, assessment + '-C1', kind='n-1')['pairs']
        assert (pair['contingency'], pair['post']) == ('Fault B', 131.0)


def test_what_a_screening_left_out_of_one_side_is_added_to_it(native, monkeypatch, faults):
    a, b, _c = faults
    window = {'window_times': [PERIOD_START]}
    path, assessment = run_with(native, monkeypatch, {
        'method': 'P',
        'reference': dict(window, kept=Sweep([NativeSub(PERIOD_START, [(a, (0, 101.0), 0)])]),
                          screening={'limit': 100.0, 'absolute': 100.0},
                          added=dict(window, kept=Sweep([NativeSub(PERIOD_START, [(b, (0, 95.0), 0)])]))),
        'scenario': dict(window, kept=Sweep([NativeSub(PERIOD_START, [(a, (0, 103.0), 0), (b, (0, 120.0), 0)])]))},
        kind="(n-1)'")
    with closing(ScenarioStore(path)) as store:
        found = result_of(store, assessment, 'n-1')
        assert (found['metadata']['method'], found['metadata']['screening']) == ('P', [{'limit': 100.0, 'absolute': 100.0}])
        points = {row['name']: raw.series(store.db, found['id'], 0, row['id'])[0]['value']
                  for row in raw.contingencies(store.db, found['id'])}
        assert points == {'Fault A': 101.0, 'Fault B': 95.0}


def test_study_times_between_the_windows_are_left_out_and_missing_ones_are_named(native, monkeypatch, faults):
    a, *_ = faults
    times = [PERIOD_START, PERIOD_START + 900, PERIOD_START + 1800, PERIOD_START + 2700]
    sweep = Sweep([NativeSub(t, [(a, (0, 101.0), 0)]) for t in times[:3]])
    path, assessment = run_with(native, monkeypatch, {'reference': {
        'kept': sweep, 'window_times': [times[0], times[2], times[3]]}})
    with closing(ScenarioStore(path)) as store:
        result = result_of(store, assessment)
        assert result['metadata']['calculated_times'] == [times[0], times[2]]
        assert result['metadata']['missing_times'] == [times[3]] and result['status'] == 'incomplete'


def test_the_course_names_the_worst_case_of_every_study_time(native, monkeypatch, faults):
    a, b, c = faults
    later = PERIOD_START + 900
    sweep = Sweep([NativeSub(PERIOD_START, [(a, (0, 101.0), 0), (b, (0, 120.0), 0), (c, UNWRITTEN, 1)]),
                   NativeSub(later, [(a, (0, 85.0), 0), (b, UNWRITTEN, 0), (c, UNWRITTEN, 0)])])
    path, assessment = run_with(native, monkeypatch, {'reference': {'kept': sweep, 'window_times': [PERIOD_START, later]}})
    with closing(ScenarioStore(path)) as store:
        result = result_of(store, assessment)
        first, second = sweeps.course(store.db, result['id'])
        assert (first['high'], first['high_contingency'], first['high_element']) == (120.0, 'Fault B', 'Line A')
        assert (first['violations'], first['elements'], first['contingencies']) == (2, 1, 2)
        assert (first['calculated'], first['not_converged']) == (3, 1)
        assert (second['high'], second['violations'], second['not_converged']) == (85.0, 0, 0)
        total, rows = sweeps.not_converged(store.db, result['id'])
        assert total == 1 and (rows[0]['contingency'], rows[0]['times'], rows[0]['first']) == ('Fault C', 1, PERIOD_START)


def test_the_course_of_chosen_elements_is_counted_as_the_stored_one(tmp_path):
    path = tmp_path / 'course.sqlite3'
    large_dataset.build(path, branches=30, cases=2, contingencies=8, window=24)
    with closing(ScenarioStore(path)) as store:
        sweeps_of = store.db.execute(
            "SELECT id, assessment_id || '-' || case_id, kind FROM assessment_results WHERE kind<>'QDS' ORDER BY id").fetchall()
        assert sweeps_of
        for result_id, scenario, kind in sweeps_of:
            for metric in ('loading', 'voltage'):
                columns = [row[0] for row in store.db.execute(
                    'SELECT column_id FROM result_columns WHERE result_id=? AND metric=?', (result_id, metric))]
                stored = sweeps.course(store.db, result_id, metric)
                assert sweeps.course(store.db, result_id, metric, columns=columns) == stored
                part = sweeps.course(store.db, result_id, metric, stored[3]['t'], stored[9]['t'], columns)
                assert part == stored[3:10]
                nothing = sweeps.course(store.db, result_id, metric, columns=[])
                assert [row['t'] for row in nothing] == [row['t'] for row in stored]
                assert all(row['high'] is None and row['violations'] == 0 for row in nothing)
            view = raw.n1_course(store.db, scenario, kind, equipment='transformer')
            lines = raw.n1_course(store.db, scenario, kind, equipment='line')
            whole = raw.n1_course(store.db, scenario, kind)
            assert [a['violations'] + b['violations'] for a, b in zip(view['points'], lines['points'])] == [
                row['violations'] for row in whole['points']]
        earlier_cells.in_sqlite(store.db)
        assert raw.n1_course(store.db, scenario, kind)['points'] is None
        assert raw.n1_course(store.db, 'no-case', kind) is None


def test_every_reader_answers_the_same_for_a_file_and_for_the_earlier_tables(tmp_path):
    path = tmp_path / 'cells.sqlite3'
    large_dataset.build(path, branches=30, cases=2, contingencies=8, window=24)

    def answers(db):
        found = {}
        for (result_id, scenario, kind) in db.execute(
                "SELECT id, assessment_id || '-' || case_id, kind FROM assessment_results WHERE kind<>'QDS' ORDER BY id").fetchall():
            [(first, last)] = db.execute('SELECT MIN(t),MAX(t) FROM result_times WHERE result_id=?', (result_id,))
            columns = [row[0] for row in db.execute('SELECT column_id FROM result_columns WHERE result_id=? ORDER BY 1', (result_id,))]
            outages = [row['id'] for row in raw.contingencies(db, result_id)]
            found[result_id] = {
                'count': sweeps.count_cells(db, result_id),
                'series': [raw.series(db, result_id, column, outage) for column in columns[::7] for outage in outages],
                'part': raw.series(db, result_id, columns[0], outages[0], first + 7200, last, limit=5, offset=2),
                'pairs': raw.n1_pairs(db, scenario, kind, limit=1000),
                'pairs in a window': raw.n1_pairs(db, scenario, kind, start=first + 7200, end=last - 7200, limit=1000),
                'compared': {metric: sorted(row for batch in sweeps.compared_cells(db, result_id, result_id, metric) for row in map(tuple, batch))
                             for metric in ('loading', 'voltage')}}
        return found
    with closing(ScenarioStore(path)) as store:
        from_file = answers(store.db)
        assert from_file and all(answer['pairs']['pairs'] and answer['compared']['loading'] for answer in from_file.values())
        earlier_cells.in_sqlite(store.db)
        assert answers(store.db) == from_file


def test_an_import_that_fails_leaves_no_file_of_cells(native, monkeypatch, faults):
    sweep = Sweep([NativeSub(PERIOD_START, [(faults[0], (0, 101.0), 0)])])
    monkeypatch.setattr(sweeps.SweepWriter, 'close', lambda *a: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError, match='disk full'):
        run_with(native, monkeypatch, {'reference': {'kept': sweep, 'window_times': [PERIOD_START]}})
    path = native[1]
    with closing(ScenarioStore(path)) as store:
        assert store.db.execute('SELECT COUNT(*) FROM sweep_values').fetchone()[0] == 0
        assert {file.name for file in values.folder(path).glob('*.parquet*')} == {
            name for name, in store.db.execute('SELECT path FROM run_values')} | {
            side for name, in store.db.execute('SELECT path FROM run_values')
            for table in values._METADATA for side in values.sidecar_names(name, table)
            if (values.folder(path) / side).exists()}
