"""What lines and transformers may carry, from the operational limits of a CGMES data set."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable, Optional

from .cgmes import DataSet

_VALUES = {"CurrentLimit": "A", "ApparentPowerLimit": "MVA"}
_LONG = 45_000  # seconds; what may last as long is permanent


def _number(text: Optional[str]) -> Optional[float]:
    try:
        value = float(text or "")
    except ValueError:
        return None
    return int(value) if value.is_integer() else round(value, 1)


class Ratings:
    def __init__(self, data: DataSet) -> None:
        self.data = data
        self.terminals: dict[str, list[tuple[float, str]]] = defaultdict(list)
        for terminal, equipment in data.links["Terminal.ConductingEquipment"].items():
            thing = data.things.get(terminal)
            self.terminals[equipment].append((_number(thing and thing.facts.get("ACDCTerminal.sequenceNumber")) or 0, terminal))
        holder = {**data.links["OperationalLimitSet.Equipment"], **data.links["OperationalLimitSet.Terminal"]}
        types = data.links["OperationalLimit.OperationalLimitType"]
        self.known: dict[str, list[tuple[str, Optional[float], float]]] = defaultdict(list)  # (unit, seconds or None, value)
        for limit, group in data.links["OperationalLimit.OperationalLimitSet"].items():
            thing = data.things.get(limit)
            unit = _VALUES.get(thing.kind) if thing else None
            if unit is None or group not in holder:
                continue
            value = _number(thing.facts.get(f"{thing.kind}.value") or thing.facts.get(f"{thing.kind}.normalValue"))
            if value and value > 0:
                kept, seconds = self._duration(types.get(limit))
                if kept:
                    self.known[holder[group]].append((unit, seconds, value))

    def _duration(self, kind: Optional[str]) -> tuple[bool, Optional[float]]:
        """Whether the limit counts as a rating, and how many seconds it may last (None: permanently)."""
        thing = self.data.things.get(kind or "")
        named = (self.data.links["OperationalLimitType.limitType"].get(kind or "")
                 or self.data.links["OperationalLimitType.kind"].get(kind or "") or "").rpartition(".")[2].casefold()
        if not named and thing:
            named = next((w for w in ("patl", "tatl", "tc") if w in thing.name.casefold()), "")
        seconds = _number(thing.facts.get("OperationalLimitType.acceptableDuration")) if thing else None
        if named == "patl" or not named and (seconds is None or seconds >= _LONG):
            return True, None
        return named in ("tatl", "") and seconds is not None, seconds

    def _lowest(self, holder: str) -> dict[tuple[str, Optional[float]], float]:
        found: dict[tuple[str, Optional[float]], float] = {}
        for unit, seconds, value in self.known.get(holder, ()):
            found[unit, seconds] = min(value, found.get((unit, seconds), value))
        return found

    def of(self, equipment: Iterable[str], sides: bool = False) -> dict[str, Any]:
        """The lowest limits of a line over its ends and sections; of a transformer with ``sides`` one value per winding."""
        parts = []
        for part in equipment:
            parts += [self._lowest(t) for _, t in sorted(self.terminals.get(part, ()))] + [self._lowest(part)]
        ends, parts = parts[:-1], [p for p in parts if p]
        found: dict[str, Any] = {}
        for key, unit in (("current_limit_A", "A"), ("power_limit_MVA", "MVA")):
            values = [p[unit, None] for p in parts if (unit, None) in p]
            if values:
                each = [p.get((unit, None)) for p in ends] if sides and unit == "A" else []
                found[key] = " / ".join("–" if v is None else f"{v:g}" for v in each) if len(set(each)) > 1 else min(values)
        if not sides:
            brief: dict[float, float] = {}
            for part in parts:
                for (unit, seconds), value in part.items():
                    if unit == "A" and seconds is not None:
                        brief[seconds] = min(value, brief.get(seconds, value))
            if brief:
                found["temporary_limits"] = ", ".join(f"{v:g} A for {_time(s)}" for s, v in sorted(brief.items(), reverse=True))
        return found


def _time(seconds: float) -> str:
    return f"{seconds / 60:g} min" if seconds >= 60 else f"{seconds:g} s"


def add(assets: list[dict], data: DataSet) -> None:
    ratings = Ratings(data)
    if not ratings.known:
        return
    for asset in assets:
        ids = asset["sources"].get("cgmes", {}).get("mRID") or []
        found = ratings.of([ids] if isinstance(ids, str) else ids, asset["type"] == "Transformer")
        asset["attributes"].update({k: {"value": v, "source": "CGMES (operational limits)"} for k, v in found.items()})
