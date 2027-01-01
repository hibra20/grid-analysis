export type Point = [number, number];
export type Mode = 'geo' | 'schematic';

export interface NetNode {
  id: string; cat: string; kind: string; tso: string; kv: number | null; lat: number | null; lon: number | null;
  station: string; station_id: string | null; uid: string | null; extra: string[]; virtual: string | null; symbol: string | null;
  cgmes: Record<string, unknown> | null; x: number; y: number; sx: number; sy: number; deg: number; est: boolean; loose: boolean;
  src: string; apart?: boolean; siting?: Attribute | null; coord_src: string | null; aid?: string; site?: string | null;
}
export interface NetLink {
  source: string; target: string; name: string; kind: string; kv: number | null; spec: string; mRID: string; tso: string;
  how: string; src?: string; cgmes?: { length_km?: number; r?: number; x?: number }; added?: boolean; dc?: boolean; subsea?: { km: number | null; source: string };
  aid?: string; gid: string; route?: Point[];
}
export interface Attribute { value: unknown; source: string }
export interface Asset {
  id: string; type: string; tso: string; source: string; nodes: string[]; attributes: Record<string, Attribute>;
  matching: { method: string; status: string };
  sources: { opc?: { mRID: string; spec?: string }; cgmes?: { mRID: string | string[]; terminals?: { terminal: string | null; node: string | null }[] } };
  conflicts: { attribute: string; detail: string; opc: string; cgmes: string }[];
}
export interface StationRecord {
  id: string; name: string; kind: string; tso: string; source: string; mrid_opc: string; mrid_cgmes: string;
  attributes: Record<string, Attribute>;
}
export interface Site { id: string; name: string; tso: string; stations: string[]; mrid_opc: string; mrid_cgmes: string; voltages: (number | null)[] }
export interface Network {
  meta: { tsos: string[]; available: string[]; unknown: string[]; excel: string[]; excel_created: string; excel_columns: string[]; excel_missing: string[];
    cgmes_models: string[]; cgmes: string[]; files: string[]; options: NetworkOptions };
  cats: string[]; geo: boolean; scale: number | null;
  map: { land: Point[][]; borders: Point[][]; labels: [string, number, number][]; seas?: [string, number, number][]; projection?: number[]; src: string } | null;
  symbols: Record<string, string>;
  nodes: NetNode[]; links: NetLink[]; assets: Asset[]; stations: StationRecord[]; sites: Site[];
  quality: { id: string; category: string; severity: string; code: string; message: string; assets: string[]; nodes: string[] }[];
  kpis: Cell[][];
  multipods: { parent: string; name: string; legs: { mRID: string }[]; junctions: string[]; stations: string[]; status: string; issues: string[] }[];
  report: Cell[][]; report_header: string[]; cgmes_report: Cell[][]; cgmes_header: string[];
}
export interface NetworkOptions {
  tsos: string[]; neighbors: 'stub' | 'none'; busbars: boolean; generation: boolean; injections: 'all' | 'gen' | 'none';
  min_kv: number | null; transformer_min_kv: number | null;
  excel_tsos?: string[] | null;
  levels?: number[] | null; // in kV; without them the files decide
}
export type Cell = string | number | boolean | null | undefined;
export type Bends = Record<Mode, Record<string, Point[]>>;
