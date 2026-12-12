import type { RunQuality } from './across/acrossScenarios.ts';

/** One QDS run in the quality table: the shared REF run once, then the case run of every scenario. */
export interface QualityRow {
  key: string;
  code: string;
  name: string;
  kind: 'REF' | 'OUTAGE';
  quality: RunQuality | null;
}

export interface QualitySummary {
  runs: number;
  /** Runs whose convergence is known. */
  judged: number;
  steps: number;
  converged: number;
  notConverged: number;
  /** Runs with at least one unconverged step. */
  affectedRuns: number;
  stepsWithMissing: number;
  /** 'ok': every judged step converged · 'warning': some did not · 'unknown': nothing could be judged. */
  tone: 'ok' | 'warning' | 'unknown';
}

interface ScenarioLike { id: string; name: string; quality?: { REF: RunQuality | null; OUTAGE: RunQuality | null } }

export function qualityRows(scenarios: readonly ScenarioLike[], codeOf: (id: string) => string): QualityRow[] {
  const rows: QualityRow[] = [];
  const references = new Set<string>();
  scenarios.forEach((s) => {
    const ref = s.quality?.REF ?? null;
    const key = ref?.run_id ?? `REF|${s.id}`;
    if (!references.has(key)) {
      references.add(key);
      rows.push({ key, code: 'REF', name: references.size > 1 ? `Reference for ${codeOf(s.id)}` : 'Reference (no outage)', kind: 'REF', quality: ref });
    }
  });
  for (const s of scenarios) {
    rows.push({ key: s.quality?.OUTAGE?.run_id ?? `OUTAGE|${s.id}`, code: codeOf(s.id), name: s.name, kind: 'OUTAGE', quality: s.quality?.OUTAGE ?? null });
  }
  return rows;
}

export function summariseQuality(rows: readonly QualityRow[]): QualitySummary {
  const summary: QualitySummary = { runs: rows.length, judged: 0, steps: 0, converged: 0, notConverged: 0, affectedRuns: 0, stepsWithMissing: 0, tone: 'unknown' };
  for (const { quality } of rows) {
    if (!quality) continue;
    summary.stepsWithMissing += quality.steps_with_missing;
    if (quality.converged === null || quality.not_converged === null) continue;
    summary.judged += 1;
    summary.steps += quality.steps;
    summary.converged += quality.converged;
    summary.notConverged += quality.not_converged;
    if (quality.not_converged > 0) summary.affectedRuns += 1;
  }
  summary.tone = summary.judged === 0 ? 'unknown' : summary.notConverged > 0 ? 'warning' : 'ok';
  return summary;
}

export interface ScenarioConvergence {
  converged: number;
  /** Time steps of the case run, including those the study period expects but the run has no row for. */
  expected: number;
  missing: number;
  /** 0–100, rounded down to one decimal: 100 only when every step converged. */
  percent: number;
  /** Share of the reference run, only when it is worse than the case run. */
  reference: number | null;
}

const runShare = (quality: RunQuality | null | undefined) => {
  if (!quality || quality.converged === null) return null;
  const missing = quality.missing_steps ?? 0;
  const expected = quality.steps + missing;
  return expected ? { converged: quality.converged, expected, missing, percent: Math.floor((quality.converged * 1000) / expected) / 10 } : null;
};

/** How much of the study period the load flow of a scenario solved; null when the run does not record it. */
export function scenarioConvergence(quality: ScenarioLike['quality']): ScenarioConvergence | null {
  const run = runShare(quality?.OUTAGE);
  if (!run) return null;
  const reference = runShare(quality?.REF)?.percent;
  return { ...run, reference: reference !== undefined && reference < run.percent ? reference : null };
}

/** "hours" for an hourly run, otherwise "time steps (15 min)". */
export function stepUnit(stepSeconds: number | null | undefined): string {
  if (stepSeconds === 3600) return 'hours';
  if (!stepSeconds) return 'time steps';
  return stepSeconds % 3600 === 0 ? `time steps (${stepSeconds / 3600} h)` : `time steps (${Math.round(stepSeconds / 60)} min)`;
}
