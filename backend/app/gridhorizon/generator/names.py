from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

VOLTAGE_CLASSES = [(300, "380/400 kV"), (200, "220/225 kV"), (130, "150 kV"), (100, "110 kV"), (0, "< 100 kV")]
CATEGORY_ORDER = [c for _, c in VOLTAGE_CLASSES] + [
    "unknown", "Transformer", "Generating field", "Generation", "Load", "Compensation", "Equivalent injection",
    "Converter", "Busbar", "Multipod node", "Border node", "Foreign"]
CATEGORY = {"Load": "Load", "Capacitor": "Compensation", "Reactor": "Compensation", "SVC": "Compensation",
            "Equivalent injection": "Equivalent injection", "Converter": "Converter"}
COLOUR_SUFFIX = r"\s+(wit|zwart|rood|oranje|paars|blauw|grijs|wei[sß]+|schwarz|blau|rot|gr[uü]n|white|black)$"


def voltage_class(kv):
    return next(name for limit, name in VOLTAGE_CLASSES if kv >= limit) if kv and kv > 0 else "unknown"


def same_voltage(a, b, tolerance=0.12):
    return bool(a and b) and abs(a - b) / max(a, b) < tolerance


def chosen_voltage(kv, levels):
    """Whether a voltage belongs to the levels someone chose; without a choice every voltage does."""
    return levels is None or any(same_voltage(kv, level) for level in levels)


def norm_key(text):
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def same_id(text):
    return str(text or "").strip().lstrip("_").lower()


def km(a, b):
    if not a or not b:
        return 1e9
    return math.hypot((a[0] - b[0]) * 111.2, (a[1] - b[1]) * 111.2 * math.cos(math.radians((a[0] + b[0]) / 2)))


def number(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else None
    match = re.fullmatch(r"\s*(-?\d+(?:[.,]\d+)?)\s*(?:kV|°)?\s*", str(value), re.IGNORECASE)
    return float(match[1].replace(",", ".")) if match else None


def station_name(name):
    name = re.split(r"\s+(?:\d{2,3}\s*kV|Rail|Busbar|Sammelschiene)\b", name, flags=re.I)[0]
    return re.sub(r"\s+\d{2,3}$", "", name).strip()


def split_station(text):
    text = re.sub(r"\s+", " ", str(text)).strip()
    match = re.match(r"(.*?)\s*_(\d+)$", text)
    return (match[1].strip(), float(match[2])) if match else (text, None)


def split_line_name(name, known=frozenset()):
    name = re.sub(r"^\d{3}\s+\d+\s+", "", name)
    name = re.sub(r"\s*\d{3}\s*k[Vv].*$", "", name)
    name = re.sub(COLOUR_SUFFIX, "", name, flags=re.I)
    name = re.sub(r"\s+\d{3}$", "", name.strip())
    for separator in (r"\s*>>\s*", r"\s+[-–]\s+", r"[-–]"):
        found = [(name[:m.start()].strip(), name[m.end():].strip()) for m in re.finditer(separator, name)]
        found = [pair for pair in found if all(pair)]
        if found:
            return list(max(found, key=lambda pair: sum(norm_key(p) in known for p in pair)))
    return None


def node_pairs(spec):
    for part in (spec or "").split(";"):
        part = part.strip()
        if len(part) >= 17:
            yield part[0:8], part[9:17]


def node_codes(spec):
    for part in (spec or "").split(";"):
        part = part.strip()
        if len(part) >= 8:
            yield part[0:8]
        if len(part) >= 17:
            yield part[9:17]


def section_keys(spec):
    out = []
    for part in (spec or "").split(";"):
        part = part.strip()
        if len(part) >= 17 and not part.endswith("..."):
            out.append((part[0:8], part[9:17], re.sub(r"[\s_]+", " ", part[17:]).strip()))
    return out


def similarity(code, name):
    letters, name = re.sub(r"[^a-z]", "", code[1:6].lower()), re.sub(r"[^a-z]", "", name.lower())
    at = score = 0
    for letter in letters:
        found = name.find(letter, at)
        if found >= 0:
            score, at = score + 1, found + 1
    return score + (2 if name[:1] == letters[:1] else 0)


class Codes:
    """The UCTE prefixes and voltage digits, learned from the list itself."""

    def __init__(self, elements):
        digits, first, second = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
        for e in elements:
            for code in node_codes(e["spec"]):
                if code[0] == "X":
                    continue
                first[code[0]][e["tso"]] += 1
                second[code[:2]][e["tso"]] += 1
                if e["kv"] and e["kv"] > 1:
                    digits[code[6]][round(e["kv"])] += 1
        self.voltages = {d: c.most_common(1)[0][0] for d, c in digits.items()
                         if c.most_common(1)[0][1] >= 0.6 * sum(c.values())}
        self.prefixes = {}
        for prefix, count in second.items():
            top, n = count.most_common(1)[0]
            if n >= 0.9 * sum(count.values()) and first[prefix[0]].most_common(1)[0][0] != top:
                self.prefixes[prefix] = top
        for prefix, count in first.items():
            top, n = count.most_common(1)[0]
            if n >= 0.9 * sum(count.values()):
                self.prefixes[prefix] = top

    def tso(self, code):
        if not code or code[0] == "X":
            return None
        return self.prefixes.get(code[:2]) or self.prefixes.get(code[0])

    def kv(self, code):
        return self.voltages.get(code[6]) if len(code) > 6 else None


class Resolver:
    def __init__(self, elements, line_stations, codes):
        self.codes = codes
        self.busbar, self.busbar5, self.learned = {}, {}, {}
        for e in elements:
            if e["type"] == "BUB" and e["spec"]:
                for code in e["spec"].split(";"):
                    code = code.strip()
                    if len(code) >= 7:
                        self.busbar.setdefault(code[:7], (station_name(e["name"]), e["kv"], e["tso"]))
        for code, found in self.busbar.items():
            self.busbar5.setdefault(code[:5], found)
        self.station_tso = {norm_key(name): tso for name, _, tso in self.busbar.values()}
        for e in elements:
            if e["id"] not in line_stations:
                continue
            a, b = (split_station(x)[0] for x in line_stations[e["id"]])
            for c1, c2 in list(node_pairs(e["spec"]))[:1]:
                if c1[0] == "X" or c2[0] == "X":
                    for code in (c1, c2):
                        if code[0] != "X":
                            self.learn(code, a if similarity(code, a) >= similarity(code, b) else b)
                elif similarity(c1, a) + similarity(c2, b) >= similarity(c1, b) + similarity(c2, a):
                    self.learn(c1, a)
                    self.learn(c2, b)
                else:
                    self.learn(c1, b)
                    self.learn(c2, a)

    def learn(self, code, name):
        self.learned.setdefault(code[:6], name)

    def known(self, code):
        code = code.strip()
        return code[:1] == "X" or code[:6] in self.learned or code[:7] in self.busbar or code[:5] in self.busbar5

    def resolve(self, code, kv, tso, line=False):
        code = code.strip()
        if len(code) < 7:
            return None
        if code[0] == "X":
            return "X-node " + code[:7].rstrip("*_ "), kv, "X"
        bar = self.busbar.get(code[:7])
        voltage = kv if line and kv else (bar[1] if bar and bar[1] else None) or self.codes.kv(code) or kv
        owner = self.codes.tso(code) or tso
        if code[:6] in self.learned:
            return self.learned[code[:6]], voltage, owner
        if bar or code[:5] in self.busbar5:
            bar = bar or self.busbar5[code[:5]]
            return bar[0], voltage, bar[2]
        return code[:6].rstrip("_* "), voltage, owner

    def ends(self, spec, kv, tso, line=False, need_known=False):
        for c1, c2 in node_pairs(spec):
            if need_known and not (self.known(c1) and self.known(c2)):
                continue
            a, b = self.resolve(c1, kv, tso, line), self.resolve(c2, kv, tso, line)
            if a and b:
                return a, b
        return None


_STANDARD = (750, 500, 400, 380, 330, 300, 275, 225, 220, 150, 132, 110)
_UCTE_DIGITS = {"0": 750, "1": 380, "2": 220, "3": 150, "4": 120, "5": 110, "6": 70, "7": 27, "8": 330, "9": 500}
_WITH_UNIT = re.compile(r"(?<![\d.,/])((?:\d{1,3}(?:[.,]\d+)?\s*[/|-]\s*)*)(\d{1,3}(?:[.,]\d+)?)\s*[-_]?\s*kV(?![a-z])", re.IGNORECASE)
_UNIT_FIRST = re.compile(r"(?<![a-z0-9])kV\s*[-_]?(\d{2,3})(?!\d)", re.IGNORECASE)
_NODE_CODE = re.compile(r"^[A-Z][A-Z0-9_\- ]{5}(\d)[A-Z0-9_ *]?$")


def voltage_in(text, code=False):
    """(kV, how sure) a text names: 3 with its unit, 1 as a usual number or UCTE code; (None, 0) if it is not clear."""
    text = text or ""
    named = {float(m[2].replace(",", ".")) for m in _WITH_UNIT.finditer(text) if not m[1]} \
        | {float(m[1]) for m in _UNIT_FIRST.finditer(text)}
    several = any(m[1] for m in _WITH_UNIT.finditer(text))
    if named or several:
        return (named.pop(), 3) if len(named) == 1 and not several else (None, 0)
    usual = {int(v) for v in re.findall(r"(?<![\d.,])(\d{3})(?![\d]|[.,]\d)", text) if int(v) in _STANDARD}
    if len(usual) == 1:
        return float(usual.pop()), 1
    found = _NODE_CODE.match(text.strip()) if code and not usual else None
    return (float(_UCTE_DIGITS[found[1]]), 1) if found else (None, 0)


def usual_voltage(kv):
    """The nominal voltage a measured or rated one belongs to."""
    near = [v for v in (750, 500, 380, 330, 220, 150, 110) if abs(kv - v) <= 0.13 * v]
    return float(min(near, key=lambda v: abs(kv - v * 1.03))) if near else float(round(kv))
