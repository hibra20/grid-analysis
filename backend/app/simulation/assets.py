"""Durable identity of equipment across analyses (D001).

`gl_elements` describes an element as one analysis saw it (name, class, path, grid, kV, mRID); its key `element_id`
comes from the PowerFactory path, so renaming or moving an object changes it. `gl_assets` is the piece of equipment
itself, and `gl_element_assets` says which asset each element of an analysis is, and on what evidence:

    mrid       the same CIM RDF ID as an asset seen before (the only verified match)
    element    the same element key (project and object path) as before; not confirmed by an mRID
    new        first sighting
    ambiguous  several elements of the analysis carry the same mRID, so it is not used for any of them

Names are never used. Only analyses imported with this layout are assigned; nothing older is changed.
"""

import hashlib
from collections import Counter


def _new_id(db, *candidates):
    for text in candidates:
        identifier = hashlib.sha256(text.encode('utf-8')).hexdigest()
        if db.execute('SELECT 1 FROM gl_assets WHERE id=?', (identifier,)).fetchone() is None:
            return identifier
    raise ValueError('No free asset identifier for ' + candidates[0])


def assign(db, assessment_id):
    """Link every element of the analysis that has no asset yet; the caller owns the transaction.

    Returns the number of new links by kind of match, e.g. {'mrid': 120, 'new': 3}.
    """
    created = db.execute('SELECT created_at FROM gl_assessments WHERE id=?', (assessment_id,)).fetchone()
    if created is None:
        raise ValueError('Unknown analysis: ' + assessment_id)
    rows = db.execute(
        'SELECT e.element_id, e.mrid FROM gl_elements e WHERE e.assessment_id=? AND NOT EXISTS '
        '(SELECT 1 FROM gl_element_assets l WHERE l.assessment_id=e.assessment_id AND l.element_id=e.element_id) '
        'ORDER BY e.element_id', (assessment_id,)).fetchall()
    counts = Counter(mrid for (mrid,) in db.execute(
        'SELECT mrid FROM gl_elements WHERE assessment_id=? AND mrid IS NOT NULL', (assessment_id,)))
    claimed = {asset for (asset,) in db.execute(
        'SELECT asset_id FROM gl_element_assets WHERE assessment_id=?', (assessment_id,))}
    # The asset each element key stood for in the analyses assigned before, newest first.
    previous = {}
    for element, asset, mrid in db.execute(
            'SELECT l.element_id, l.asset_id, a.mrid FROM gl_element_assets l JOIN gl_assets a ON a.id=l.asset_id '
            'JOIN gl_assessments s ON s.id=l.assessment_id WHERE l.assessment_id<>? '
            'ORDER BY s.created_at, s.rowid', (assessment_id,)):
        previous[element] = (asset, mrid)
    found = Counter()

    def link(element, asset, match):
        db.execute('INSERT INTO gl_element_assets (assessment_id, element_id, asset_id, match) VALUES (?,?,?,?)',
                   (assessment_id, element, asset, match))
        claimed.add(asset)
        found[match] += 1

    def create(element, mrid):
        identifier = _new_id(db, *(['mrid|' + mrid] if mrid else []), 'element|' + element,
                             'element|{}|{}'.format(element, assessment_id))
        db.execute('INSERT INTO gl_assets (id, mrid, first_assessment_id, created_at) VALUES (?,?,?,?)',
                   (identifier, mrid, assessment_id, created[0]))
        return identifier

    # First every verified match, so that no weaker rule takes an asset away from its mRID.
    remaining = []
    for element, mrid in rows:
        trusted = mrid if mrid and counts[mrid] == 1 else None
        asset = db.execute('SELECT id FROM gl_assets WHERE mrid=?', (trusted,)).fetchone() if trusted else None
        if asset and asset[0] not in claimed:
            link(element, asset[0], 'mrid')
        else:
            remaining.append((element, mrid, trusted))
    for element, mrid, trusted in remaining:
        ambiguous = bool(mrid) and trusted is None
        asset, known = previous.get(element, (None, None))
        # An asset with another mRID is another piece of equipment, even at the same path.
        usable = asset is not None and asset not in claimed and (trusted is None or known is None)
        if usable:
            if trusted:
                db.execute('UPDATE gl_assets SET mrid=? WHERE id=?', (trusted, asset))
            link(element, asset, 'ambiguous' if ambiguous else 'element')
        else:
            link(element, create(element, trusted), 'ambiguous' if ambiguous else 'new')
    return dict(found)
