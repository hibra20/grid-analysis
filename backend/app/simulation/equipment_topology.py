"""Read only native terminal references; grid names and SVG proximity never imply connectivity."""
from app.simulation import across
from app.simulation.names import file_name


def available(db):
    return bool(db.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name=?",
                           (file_name(db, 'element_terminals'),)).fetchone())


def connections(store, analysis, element_id, offset=0, limit=100):
    db = store.db
    analysis = across.resolve_analysis(db, analysis)
    master = db.execute('SELECT element_id,name,class_name,grid,nominal_kv FROM elements WHERE assessment_id=? AND element_id=?',
                        (analysis, element_id)).fetchone()
    if master is None:
        return None
    result = dict(analysis=analysis, element_id=element_id, available=False, terminals=[], related=[], total=0,
                  offset=offset, limit=limit, next=None, source='native_terminals',
                  reason='Für dieses Betriebsmittel sind keine nativen Anschlussdaten gespeichert.')
    if not available(db):
        return result
    own = [dict(row) for row in db.execute('SELECT terminal,bus_id,bus_name,bus_path,nominal_kv FROM element_terminals '
                                         'WHERE assessment_id=? AND element_id=? ORDER BY CASE terminal '
                                         "WHEN 'bushv' THEN 0 WHEN 'busmv' THEN 1 WHEN 'buslv' THEN 2 ELSE 3 END,terminal",
                                         (analysis, element_id))]
    result['terminals'] = own
    bus_ids = list(dict.fromkeys(row['bus_id'] for row in own))
    if master['class_name'] == 'ElmTerm':
        bus_ids = [element_id]
    if not bus_ids:
        return result
    placeholders = ','.join('?' for _ in bus_ids)
    references = db.execute('SELECT 1 FROM element_terminals WHERE assessment_id=? AND bus_id IN (' + placeholders + ') LIMIT 1',
                            (analysis, *bus_ids)).fetchone()
    if not references:
        return result
    result.update(available=True, reason='Anschlüsse aus dem importierten Netzmodell; kein Nachweis des aktuellen Schaltzustands.')
    candidate = ('WITH candidates(id) AS (SELECT bus_id FROM element_terminals WHERE assessment_id=? AND bus_id IN (' + placeholders + ') '
                 'UNION SELECT element_id FROM element_terminals WHERE assessment_id=? AND bus_id IN (' + placeholders + ')) ')
    params = (analysis, *bus_ids, analysis, *bus_ids)
    result['total'] = db.execute(candidate + 'SELECT COUNT(*) FROM candidates WHERE id!=?', (*params, element_id)).fetchone()[0]
    rows = db.execute(candidate + 'SELECT c.id,e.name,e.class_name,e.grid,e.nominal_kv FROM candidates c '
                      'LEFT JOIN elements e ON e.assessment_id=? AND e.element_id=c.id WHERE c.id!=? '
                      'ORDER BY CASE WHEN c.id IN (' + placeholders + ') THEN 0 ELSE 1 END,COALESCE(e.name,c.id),c.id LIMIT ? OFFSET ?',
                      (*params, analysis, element_id, *bus_ids, limit, offset)).fetchall()
    for row in rows:
        item = dict(row)
        direct = item['id'] in bus_ids
        via = [dict(r) for r in db.execute('SELECT terminal,bus_id,bus_name,nominal_kv FROM element_terminals '
                                         'WHERE assessment_id=? AND ' + ('bus_id=?' if direct else 'element_id=? AND bus_id IN (' + placeholders + ')') +
                                         ' ORDER BY terminal LIMIT 3', (analysis, item['id'], *([] if direct else bus_ids)))]
        if direct and own:
            via = [terminal for terminal in own if terminal['bus_id'] == item['id']]
        if direct and not item['name'] and via:
            item.update(name=via[0]['bus_name'], class_name='ElmTerm', nominal_kv=via[0]['nominal_kv'])
        item.update(monitored=row['name'] is not None, relation='terminal' if direct else 'shared_bus', via=via)
        result['related'].append(item)
    if offset + len(rows) < result['total']:
        result['next'] = offset + len(rows)
    return result
