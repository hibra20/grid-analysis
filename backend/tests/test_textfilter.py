import sqlite3

from app.core import textfilter


def test_same_rules_as_the_dashboard_filter():
    m = textfilter.matcher
    assert m('') is None and m(' , ; ') is None
    assert m('lk')('Line LK3') and m('lk')('Line BLK3') and not m('lk')('Busbar B1')
    assert m('LK*')('LK3 Nord') and m('LK*')('Line LK3') and m('LK*')('Line_LK3') and not m('LK*')('Line BLK3')
    assert m('L?3')('L13') and not m('L?3')('L113')
    both = m('LK*, T*; -LK9*')
    assert both('LK1') and both('Transformer T9') and not both('LK9') and not both('Line L4')
    assert m('-Busbar')('Line L1') and not m('-Busbar')('Busbar B1')
    assert m('north')('Line L1', 'North', 380) and not m('l1 north')('Line L1', 'North')
    assert not m('a.b')('axb') and m('(1)')('Line (1)')


def test_sqlite_function_filters_and_counts():
    db = sqlite3.connect(':memory:')
    textfilter.register(db)
    db.execute('CREATE TABLE t(name TEXT, variable TEXT)')
    db.executemany('INSERT INTO t VALUES(?,?)', [('LK1', 'c:loading'), ('LK9', 'c:loading'), ('Busbar B1', 'm:u')])
    count = lambda q: db.execute('SELECT COUNT(*) FROM t WHERE text_match(?,name,variable)=1', (q,)).fetchone()[0]  # noqa: E731
    assert count('') == 3
    assert count('LK*, -LK9') == 1
    assert count('m:u') == 1
