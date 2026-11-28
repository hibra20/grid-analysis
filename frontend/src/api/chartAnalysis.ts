import api from './client';
import { withCache } from './cache';

export interface ChartRow {
  [key: string]: string | number | boolean | null | undefined | number[] | number[][];
}
export interface ChartPanel {
  kind: string;
  title: string;
  unit: string;
  x_label: string;
  y_label: string;
  rows: ChartRow[];
  method?:string;
  pairs?:number;
  hours?:number;
  correlation?: number | null;
  regression?: { slope: number | null; intercept: number | null };
  time_axis?: boolean;
  complete?: boolean;
  total_events?: number;
  total_equipment?: number;
  total_groups?: number;
  full_pairs?: number;
  full_points?: number;
  total_intensity?: number;
  total_hours?: number;
  total?: number;
  concentration?: number;
  note?: string;
  sparse?: boolean;
  density?: boolean;
  cost_duration?: boolean;
  positive_cost_top_decile_share?: number|null;
  limits?: {lower_limit:number|null;upper_limit:number|null}[];
  total_cells?:number;
  coverage?: { name: string; complete: boolean; missing_pairs: number; supplied_plant_hours: number; expected_plant_hours: number }[];
}
export interface ChartAnalysis {
  panels: ChartPanel[];
  coverage: { metric: string; unit: string; observations: number; expected_element_hours: number | null; valid_element_hours: number | null; missing_element_hours: number | null; elements: number; scenarios: number }[];
  notes: string[];
  source: 'complete_results';
  estimated_density: boolean;
  weighting: string;
}

export async function analyzeChart(request: Record<string, unknown>, signal: AbortSignal): Promise<ChartAnalysis> {
  return withCache(`custom-chart|${JSON.stringify(request)}`,
    async () => (await api.post<ChartAnalysis>('/custom-charts', request, { signal })).data,
    { ttlMs: 600_000 });
}
