import { scopeParams, type EvaluationScope } from '../util/grids';
import api from './client';
import { expandClock, type SimulationClock } from './simulationClock';

export type NetworkMetric = 'loading' | 'voltage' | 'active_power' | 'redispatch';
export interface HeatCell { t: number; value: number }
export interface NetworkTimeline {
  analysis: string; times: number[]; columns: { start: number; end: number }[];
  scenarios: { id: string; name: string; has_qds: boolean; cells: (HeatCell | null)[] }[];
  metric: NetworkMetric; interval_steps: number; element: string | null; delivery: Delivery | null;
  /** The UTC bucket length of each column when a resolution was chosen; null: `points` columns of equal steps. */
  bucket_seconds?: number | null;
}
export interface Delivery { id: string; source: string; quantity_kind: string; created_at: string; rows: number }
export interface PlantHour {
  element_id: string; name: string; class_name: string; grid: string; nominal_kv: number | null;
  scenario_id: string; scenario_name: string; active_power_mw: number | null;
  energy_mwh: number | null; price_eur_per_mwh: number | null; cost_eur: number | null;
}
export interface NetworkHour {
  analysis: string; t: number; hour_start: number; delivery: Delivery | null;
  scenarios: { id: string; name: string; has_time: boolean; ref_run_id: string | null; loading_max: number | null; loading_over: number | null;
    value: number | null; ref: number | null; metric: string | null; outaged: boolean;
    redispatch: { energy_mwh: number; cost_eur: number; hours: number } | null; redispatch_expected_plants: number }[];
  plants: PlantHour[];
  element: { element_id: string; name: string; class_name: string; grid: string; nominal_kv: number | null } | null;
}
export interface EquipmentMetric {
  id: string; name: string; unit: string; lower: number | null; upper: number | null;
  value: number | null; ref: number | null; delta: number | null;
}
export interface EquipmentHour {
  analysis: string; t: number; hour_start: number; delivery: Delivery | null;
  element: NonNullable<NetworkHour['element']>;
  scenarios: { id: string; name: string; has_time: boolean; has_qds: boolean; outaged: boolean;
    metrics: EquipmentMetric[]; redispatch: { energy_mwh: number; price_eur_per_mwh: number; cost_eur: number } | null }[];
}
export type PlotMetric = 'loading' | 'voltage' | 'active_power' | 'reactive_power' | 'cost' | 'energy';
/** A generator's totals over a period; null: not recorded, never zero. */
export interface EquipmentTotals {
  analysis: string; element_id: string; scenario_id: string; delivery: boolean;
  generation: { mwh: number; hours: number } | null;
  redispatch: { energy_mwh: number; cost_eur: number; hours: number } | null;
}
export interface EquipmentAvailability {
  analysis: string; element_id: string;
  scenarios: { id: string; name: string; metrics: { id: PlotMetric; unit: string; count: number; from: number; to: number }[] }[];
}
export interface EquipmentClock {
  analysis: string; element_id: string; scenario_id: string; metric: PlotMetric;
  clock: SimulationClock; count: number; from: number; to: number;
}
export interface EquipmentConnections {
  analysis: string; element_id: string; available: boolean; reason: string; total: number; next: number | null;
  terminals: { terminal: string; bus_id: string; bus_name: string; nominal_kv: number | null }[];
  related: { id: string; name: string; class_name: string; grid: string | null; nominal_kv: number | null;
    monitored: boolean; relation: 'terminal' | 'shared_bus'; via: { terminal: string; bus_id: string; bus_name: string; nominal_kv: number | null }[] }[];
}

export const networkApi = {
  async timeline(params: { analysis: string | null; element?: string; metric: NetworkMetric; start?: number; end?: number; bucket_seconds?: number; grid?: string | null; kv?: number | null; scope?: EvaluationScope }, signal: AbortSignal) {
    const { data } = await api.get<NetworkTimeline & { clock?: SimulationClock }>('/network/timeline', {
      params: { ...params, scope: undefined, ...(params.scope ? scopeParams(params.scope) : {}), compact: true }, signal,
    });
    return data.clock ? { ...data, times: expandClock(data.clock) } : data;
  },
  async hour(params: { analysis: string | null; t: number; element?: string; grid: string | null; kv: number | null; scope?: EvaluationScope }, signal: AbortSignal) {
    return (await api.get<NetworkHour>('/network/at-time', { params: { ...params, scope: undefined, ...(params.scope ? scopeParams(params.scope) : {}) }, signal })).data;
  },
  async equipmentHour(params: { analysis: string | null; t: number; element: string }, signal: AbortSignal) {
    return (await api.get<EquipmentHour>('/network/equipment-at-time', { params, signal })).data;
  },
};
