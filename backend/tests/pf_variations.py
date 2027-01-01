"""Synthetic expansion stages and the PowerFactory questions about them."""

from tests.gridlens_fixture import PFObject

ADD, DELETE, DELTA = 'add', 'delete', 'delta'


class Stage(PFObject):
    def __init__(self, name, moment, excluded=False):
        super().__init__(name, 'IntSstage', tAcTime=moment)
        self.changes, self.excluded = {}, excluded

    def IsExcluded(self):
        return float(self.excluded)

    def ReadValue(self, item, attribute):
        change = self.changes.get(item)
        return [0, change[1]] if change and change[0] == DELTA and attribute == 'outserv' else [1, 0]


class Variation(PFObject):
    def __init__(self, name, *stages):
        super().__init__(name, 'IntScheme')
        self.stages = stages

    def GetContents(self, pattern='*', *_recursive):
        return list(self.stages) if pattern == '*.IntSstage' else []


class Varied:
    """Equipment that answers what the stages of `self.app` do to it."""

    def _changes(self):
        found = [(stage.tAcTime, stage.changes[self][0]) for stage in self.app.stages()
                 if self in stage.changes and not stage.excluded]
        return sorted(found, key=lambda item: item[0])

    def IsObjectModifiedByVariation(self, add, delete, delta):
        wanted = {kind for kind, asked in ((ADD, add), (DELETE, delete), (DELTA, delta)) if asked}
        return int(any(kind in wanted for _t, kind in self._changes()))

    def IsObjectActive(self, moment):
        assert isinstance(moment, int)
        there = not any(kind == ADD for _t, kind in self._changes())
        for t, kind in self._changes():
            if t <= moment and kind != DELTA:
                there = kind == ADD
        return int(there)


class VariedApp:
    """The questions about network variations; `active` are the variations, `equipment` what they may change."""
    active, scenario, equipment = (), None, ()

    def stages(self):
        return [stage for variation in self.active for stage in variation.stages]

    def GetActiveNetworkVariations(self):
        return list(self.active)

    def GetActiveScenario(self):
        return self.scenario

    def GetCalcRelevantObjects(self, pattern, out_of_service=1, topology=0, hidden=0):
        if not hidden:  # only the variations ask for equipment that is hidden at the study time
            return []
        assert out_of_service == 1
        return [item for item in self.equipment if '*.' + item.kind in pattern.split(',')]

    def GetTouchingExpansionStages(self, item):
        return [stage for stage in self.stages() if item in stage.changes]
