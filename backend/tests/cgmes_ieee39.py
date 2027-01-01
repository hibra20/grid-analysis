"""The IEEE 39-bus network of tests/ieee39.py as a CGMES 2.4.15 data set (EQ and TP), with the mRIDs the model carries."""

import io
import uuid
import zipfile

from tests import ieee39

CIM = 'http://iec.ch/TC57/2013/CIM-schema-cim16#'
RDF = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#'
MD = 'http://iec.ch/TC57/61970-552/ModelDescription/1#'


def mrid(name):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, 'ieee39/' + name))


def model():
    """The PowerFactory model of the tests, every monitored element with its CIM RDF ID."""
    found = ieee39.Ieee39()
    for item in (*found.branches, *found.buses, *found.sources, *found.loads):
        item.cimRdfId = ['_' + mrid(item.loc_name)]
    return found


def _stations():
    """{bus: station}: the two sides of a transformer stand in one station."""
    station = {n: n for n in ieee39.POSITIONS}
    for a, b in ieee39.TRANSFORMERS:
        old, new = station[b], station[a]
        station = {n: new if s == old else s for n, s in station.items()}
    return station


class _Profile:
    def __init__(self, name):
        self.parts = ['<md:FullModel rdf:about="urn:uuid:{}"><md:Model.profile>http://entsoe.eu/CIM/{}</md:Model.profile>'
                      '<md:Model.modelingAuthoritySet>http://ieee.test</md:Model.modelingAuthoritySet></md:FullModel>'
                      .format(mrid(name), name)]

    def add(self, kind, identifier, name='', about=False, **values):
        inside = ['<cim:IdentifiedObject.name>{}</cim:IdentifiedObject.name>'.format(name)] if name else []
        for key, value in values.items():
            key = key.replace('__', '.')
            inside.append('<cim:{} rdf:resource="#_{}"/>'.format(key, value[1]) if isinstance(value, tuple)
                          else '<cim:{0}>{1}</cim:{0}>'.format(key, value))
        self.parts.append('<cim:{0} rdf:{1}_{2}">{3}</cim:{0}>'.format(
            kind, 'about="#' if about else 'ID="', identifier, ''.join(inside)))

    def text(self):
        return ('<?xml version="1.0" encoding="UTF-8"?><rdf:RDF xmlns:rdf="{}" xmlns:cim="{}" xmlns:md="{}">{}</rdf:RDF>'
                .format(RDF, CIM, MD, ''.join(self.parts)))


def files(leave_out=(), more_lines=()):
    """{file name: XML text}; `leave_out` names branches the files do not have, `more_lines` are further bus pairs."""
    eq, tp = _Profile('EquipmentCore/3/1'), _Profile('Topology/4/1')
    station, ref = _stations(), lambda name: ('ref', mrid(name))
    eq.add('GeographicalRegion', mrid('region'), 'IEEE')
    eq.add('SubGeographicalRegion', mrid('sub'), 'IEEE', SubGeographicalRegion__Region=ref('region'))
    for kv in sorted({ieee39.kv_of(n) for n in station}):
        eq.add('BaseVoltage', mrid('kv%s' % kv), '%s kV' % kv, BaseVoltage__nominalVoltage=kv)
    for s in sorted(set(station.values())):
        eq.add('Substation', mrid('station%d' % s), 'Station %02d' % s, Substation__Region=ref('sub'))

    def terminal(equipment, number, bus):
        key = '{}/{}'.format(equipment, number)
        eq.add('Terminal', mrid(key), key, Terminal__ConductingEquipment=ref(equipment), ACDCTerminal__sequenceNumber=number)
        tp.add('Terminal', mrid(key), about=True, Terminal__TopologicalNode=ref(ieee39.bus_name(bus)))

    for n in sorted(station):
        level, kv = 'level%d' % n, ref('kv%s' % ieee39.kv_of(n))
        eq.add('VoltageLevel', mrid(level), 'Level %02d' % n, VoltageLevel__Substation=ref('station%d' % station[n]),
               VoltageLevel__BaseVoltage=kv)
        tp.add('TopologicalNode', mrid(ieee39.bus_name(n)), ieee39.bus_name(n),
               TopologicalNode__ConnectivityNodeContainer=ref(level), TopologicalNode__BaseVoltage=kv)
    for a, b in (*ieee39.LINES, *more_lines):
        name = ieee39.branch_name('line', a, b)
        if name not in leave_out:
            eq.add('ACLineSegment', mrid(name), name, ConductingEquipment__BaseVoltage=ref('kv%s' % ieee39.kv_of(a)))
            terminal(name, 1, a)
            terminal(name, 2, b)
    for a, b in ieee39.TRANSFORMERS:
        name = ieee39.branch_name('trafo', a, b)
        if name in leave_out:
            continue
        eq.add('PowerTransformer', mrid(name), name, Equipment__EquipmentContainer=ref('station%d' % station[a]))
        for number, bus in enumerate((a, b), 1):
            terminal(name, number, bus)
            eq.add('PowerTransformerEnd', mrid('{}/end{}'.format(name, number)), name,
                   PowerTransformerEnd__PowerTransformer=ref(name), TransformerEnd__endNumber=number,
                   TransformerEnd__Terminal=ref('{}/{}'.format(name, number)),
                   TransformerEnd__BaseVoltage=ref('kv%s' % ieee39.kv_of(bus)), PowerTransformerEnd__ratedU=ieee39.kv_of(bus))
    return {'IEEE39_EQ.xml': eq.text(), 'IEEE39_TP.xml': tp.text()}


def archive(**options):
    content = io.BytesIO()
    with zipfile.ZipFile(content, 'w', zipfile.ZIP_DEFLATED) as target:
        for name, text in files(**options).items():
            target.writestr(name, text)
    return content.getvalue()
