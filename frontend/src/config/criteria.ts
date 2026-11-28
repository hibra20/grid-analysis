/**
 * The versioned criteria profile of the results database (GET /api/simulation/criteria). It is read once before the
 * dashboard starts: the values of the active version become the limits every band, legend and verdict uses (written
 * into the same browser store the config modules read, see overrides.ts), so the evaluation in every browser follows
 * the profile of the data. Without a server answer the browser's last values stay in force.
 */
import { readOverrides, saveOverrides, type LimitOverrides } from './overrides.ts';

export interface CriteriaVersion {
  version: number;
  name: string;
  created_at: string | null;
  rules_version: string;
  values: Required<LimitOverrides>;
}
export interface CriteriaProfile {
  active: number;
  current: CriteriaVersion;
  versions: CriteriaVersion[];
  units: Record<string, string>;
  defaults: Required<LimitOverrides>;
}

let loaded: CriteriaProfile | null = null;

/** The profile read at start, or null when the server did not answer. */
export const activeCriteria = (): CriteriaProfile | null => loaded;

/** Only the values that differ from the defaults are kept as overrides, as the Limits dialog stores them. */
export function overridesOf(profile: CriteriaProfile): LimitOverrides {
  const found: LimitOverrides = {};
  for (const [key, value] of Object.entries(profile.current.values) as [keyof LimitOverrides, number][]) {
    if (value !== profile.defaults[key]) found[key] = value;
  }
  return found;
}

/** Read the profile and make its active version the limits of this browser; resolves in any case. */
export async function syncCriteria(): Promise<void> {
  try {
    const response = await fetch('/api/simulation/criteria', { headers: { Accept: 'application/json' } });
    if (!response.ok) return;
    loaded = (await response.json()) as CriteriaProfile;
    const wanted = overridesOf(loaded);
    if (JSON.stringify(wanted) !== JSON.stringify(readOverrides())) saveOverrides(wanted);
  } catch {
    // Offline or an older server: the browser's values stay in force.
  }
}
