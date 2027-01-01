"""What the active network variations change over time: which equipment does not exist, or is out of service, and when.

PowerFactory is only asked, for the activation time of every expansion stage. No study time, variation, stage or scenario is
switched and nothing is written.
"""

import gridlens_runtime as engine

# Equipment a network map can show.
CLASSES = ('ElmTerm', 'ElmLne', 'ElmTr2', 'ElmTr3', 'ElmTr4', 'ElmSind', 'ElmScap', 'ElmZpu', 'ElmCoup', 'ElmShnt', 'ElmSvs',
           'ElmVsc', 'ElmVscmono', 'ElmSym', 'ElmAsm', 'ElmGenstat', 'ElmPvsys', 'ElmLod', 'ElmXnet')
DAY = 86400   # a stage without a date has the first hours of 1970
NOT_BUILT, REMOVED, OUT_OF_SERVICE = 'not_built', 'removed', 'out_of_service'


def _dated_stages(app):
    """[(activation time, variation name, stage)] of the active variations, the earliest first."""
    found = []
    for variation in app.GetActiveNetworkVariations() or []:
        for stage in variation.GetContents('*.IntSstage') or []:
            moment = engine.finite_number(engine.safe_attr(stage, 'tAcTime'))
            if moment is not None and moment > DAY and not stage.IsExcluded():
                found.append((int(moment), engine.object_name(variation), stage))
    return sorted(found, key=lambda item: (item[0], item[1], engine.object_name(item[2])))


def _ids(obj):
    value = engine.safe_attr(obj, 'cimRdfId')
    values = value if isinstance(value, (list, tuple)) else [value]
    return sorted({text.strip() for text in values if isinstance(text, str) and text.strip()})


def _existence(obj, moments):
    """[(state, index of its first period, index after its last one)]; period 0 lies before the first stage."""
    there = [bool(obj.IsObjectActive(moment)) for moment in (moments[0] - 60, *moments)]
    found, start = [], None
    for index, active in enumerate([*there, True]):
        if not active and start is None:
            start = index
        elif active and start is not None:
            found.append((REMOVED if any(there[:start]) else NOT_BUILT, start, index))
            start = None
    return found


def _service(obj, touching, moments):
    """The same for the periods in which a stage has the equipment out of service."""
    switched = {}
    for moment, _name, stage in touching:
        code, value = engine._status_pair(stage.ReadValue(obj, 'outserv'))
        if code == 0 and value is not None:
            switched[moments.index(moment) + 1] = bool(value)
    found, start = [], None
    for index in sorted(switched):
        if switched[index] and start is None:
            start = index
        elif not switched[index] and start is not None:
            found.append((OUT_OF_SERVICE, start, index))
            start = None
    return found + ([(OUT_OF_SERVICE, start, len(moments) + 1)] if start is not None else [])


def read(app):
    """(stages, changes) of the active variations.

    Stages: [{t, variation, stage}]. Changes: [{key, name, class, mrids, states: [{state, start, end, stage}]}], only
    equipment that is missing or out of service at some time; `start` and `end` are None where a state has no limit,
    `stage` is the stage that brings it in (not_built) or causes the state.
    """
    dated = _dated_stages(app)
    if not dated:
        return [], []
    stages = [{'t': t, 'variation': name, 'stage': engine.object_name(stage)} for t, name, stage in dated]
    moments = sorted({t for t, _name, _stage in dated})
    # An active operation scenario holds the service state of the equipment; that of a stage has no effect then.
    service = app.GetActiveScenario() is None
    changes = []
    for obj in app.GetCalcRelevantObjects(','.join('*.' + kind for kind in CLASSES), 1, 0, 1) or []:
        moved, altered = obj.IsObjectModifiedByVariation(1, 1, 0), service and obj.IsObjectModifiedByVariation(0, 0, 1)
        if not moved and not altered:
            continue
        keys = {engine.object_key(stage) for stage in app.GetTouchingExpansionStages(obj) or []}
        touching = [item for item in dated if engine.object_key(item[2]) in keys]
        periods = _existence(obj, moments) if moved else []
        if altered:
            gone = {index for _state, start, end in periods for index in range(start, end)}
            periods += [period for period in _service(obj, touching, moments) if period[1] not in gone]
        limits = [None, *moments, None]
        states = []
        for state, start, end in sorted(periods, key=lambda period: period[1]):
            moment = limits[end] if state == NOT_BUILT else limits[start]
            causes = [item for item in touching if item[0] == moment] or [item for item in dated if item[0] == moment]
            states.append({'state': state, 'start': limits[start], 'end': limits[end],
                           'stage': ', '.join('{}/{}'.format(name, engine.object_name(stage)) for _t, name, stage in causes)})
        if states:
            changes.append({'key': engine.object_key(obj), 'name': engine.object_name(obj), 'class': engine.class_name(obj),
                            'mrids': _ids(obj), 'states': states})
    return stages, changes
