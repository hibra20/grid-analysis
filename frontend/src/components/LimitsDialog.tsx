import { useRef, useState } from 'react';
import { ASSESSMENT, DEFAULT_ASSESSMENT } from '../config/assessment';
import { DEFAULT_LOADING_LIMITS, LOADING_LIMITS } from '../config/loadingBands';
import { saveOverrides, type LimitOverrides } from '../config/overrides';
import { activeCriteria } from '../config/criteria';
import api from '../api/client';
import { SlidersHorizontal } from 'lucide-react';

type Field = keyof LimitOverrides;
const FIELDS: { key: Field; label: string; unit: string; step: number; current: number; fallback: number }[] = [
  { key: 'warning', label: 'Warning from', unit: '%', step: 1, current: LOADING_LIMITS.warning, fallback: DEFAULT_LOADING_LIMITS.warning },
  { key: 'overload', label: 'Overload above', unit: '%', step: 1, current: LOADING_LIMITS.overload, fallback: DEFAULT_LOADING_LIMITS.overload },
  { key: 'clear', label: 'Clear overload above', unit: '%', step: 1, current: LOADING_LIMITS.clear, fallback: DEFAULT_LOADING_LIMITS.clear },
  { key: 'severe', label: 'Strong overload above', unit: '%', step: 1, current: LOADING_LIMITS.severe, fallback: DEFAULT_LOADING_LIMITS.severe },
  { key: 'voltageLower', label: 'Voltage band, lower', unit: 'p.u.', step: 0.005, current: ASSESSMENT.voltageBandPu.lower, fallback: DEFAULT_ASSESSMENT.voltageBandPu.lower },
  { key: 'voltageUpper', label: 'Voltage band, upper', unit: 'p.u.', step: 0.005, current: ASSESSMENT.voltageBandPu.upper, fallback: DEFAULT_ASSESSMENT.voltageBandPu.upper },
  { key: 'voltageMargin', label: 'Close to the band within', unit: 'p.u.', step: 0.005, current: ASSESSMENT.voltageMarginPu, fallback: DEFAULT_ASSESSMENT.voltageMarginPu },
  { key: 'thermalReservePp', label: 'Small thermal reserve below', unit: 'pp', step: 1, current: ASSESSMENT.thermalReservePp, fallback: DEFAULT_ASSESSMENT.thermalReservePp },
  { key: 'aggravationPp', label: 'Overload aggravated by more than', unit: 'pp', step: 0.1, current: ASSESSMENT.aggravationPp, fallback: DEFAULT_ASSESSMENT.aggravationPp },
];

/**
 * The thresholds of the dashboard's evaluation, changeable for this browser. Saving reloads the dashboard so every
 * band, legend and verdict uses the new values. The hours above the limit in the n-1 charts and the counts of the time-point view use the limits
 * set for the run in PowerFactory instead; the dialog says so.
 */
export default function LimitsDialog({ className = 'ab-chip topbar-icon' }: { className?: string }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [values, setValues] = useState<Record<Field, string>>(
    () => Object.fromEntries(FIELDS.map((f) => [f.key, String(f.current)])) as Record<Field, string>);
  const parsed = Object.fromEntries(FIELDS.map((f) => [f.key, Number(values[f.key])])) as Record<Field, number>;
  const problems = [
    FIELDS.some((f) => !Number.isFinite(parsed[f.key]) || parsed[f.key] < 0) && 'Every value must be a number of at least 0.',
    !(parsed.warning < parsed.overload && parsed.overload < parsed.clear && parsed.clear < parsed.severe) && 'Loading limits must rise from warning to strong overload.',
    !(parsed.voltageLower < parsed.voltageUpper) && 'The lower voltage limit must lie below the upper one.',
  ].filter(Boolean) as string[];
  const changed = FIELDS.some((f) => f.current !== f.fallback);
  const profile = activeCriteria();
  const [name, setName] = useState('');
  const [failure, setFailure] = useState('');

  // Every save is a new version of the criteria profile of the results database; nothing is overwritten. On a server
  // that does not allow changes the values apply in this browser only, and the dialog says so.
  const store = async (values: LimitOverrides, label: string) => {
    try {
      await api.post('/criteria', { values: { ...profile?.defaults, ...values }, name: label });
    } catch (error) {
      const detail = (error as { response?: { data?: { detail?: string } } }).response?.data?.detail;
      setFailure(`${detail ?? 'The server did not save the criteria.'} They apply in this browser only.`);
      // Only what differs from the default is stored, so a later change of a default still applies.
      saveOverrides(values);
      return;
    }
    window.location.reload();
  };
  const save = () => store(Object.fromEntries(FIELDS.filter((f) => parsed[f.key] !== f.fallback).map((f) => [f.key, parsed[f.key]])), name);
  const reset = () => store({}, 'Defaults');
  const activate = async (version: number) => {
    try {
      await api.post(`/criteria/${version}/activate`);
      window.location.reload();
    } catch {
      setFailure('This version could not be made active on this server.');
    }
  };

  return (
    <>
      <button type="button" className={className} aria-pressed={changed} onClick={() => dialog.current?.showModal()}
        aria-label={`Grenzwerte${profile ? ` · v${profile.active}` : changed ? ' · geändert' : ''}`}
        title={profile ? `Grenzwerte · Kriterien-Version ${profile.active}: ${profile.current.name}` : 'Grenzwerte der Bewertung (dieser Browser)'}>
        <SlidersHorizontal size={16} aria-hidden />
      </button>
      <dialog ref={dialog} className="ab-dialog" aria-label="Evaluation limits">
        <div className="ab-dialog__head">
          <h3 className="across-card__title">Evaluation limits</h3>
          <button type="button" className="ab-chip" onClick={() => dialog.current?.close()}>Close</button>
        </div>
        <p className="across-card__hint">
          These thresholds decide bands, verdicts and key figures of the summary. Saving makes a new version of the criteria
          profile of this results database (the earlier versions stay and can be made active again); every browser that
          opens the database uses the active version. The hours above the
          limit in the n-1 charts and the violation counts of the time-point view use the limits set for the run in
          PowerFactory (case manager settings). With limits other than 100/110/120 % the server recalculates each scenario once.
        </p>
        <div className="ab-limits">
          {FIELDS.map((f) => (
            <label key={f.key} className="ab-limits__row">
              <span>{f.label}</span>
              <input type="number" className="ab-control" step={f.step} min={0} value={values[f.key]}
                onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))} />
              <span className="ab-sub">{f.unit} · default {f.fallback}</span>
            </label>
          ))}
        </div>
        {problems.map((p) => <p key={p} role="alert" className="ab-dialog__limits">{p}</p>)}
        {failure && <p role="alert" className="ab-dialog__limits">{failure}</p>}
        <label className="ab-limits__row"><span>Name of the new version</span>
          <input className="ab-control" value={name} maxLength={200} placeholder="e.g. Winter 2026" onChange={(e) => setName(e.target.value)} /><span /></label>
        {profile && (
          <details className="mt-2">
            <summary className="ab-sub">Versions of the criteria profile · active: v{profile.active} ({profile.current.name}, rules {profile.current.rules_version})</summary>
            <table className="ab-table mt-1"><tbody>{profile.versions.map((v) => (
              <tr key={v.version}>
                <td>v{v.version}</td><td>{v.name}</td><td className="ab-sub">{v.created_at ?? 'built in'}</td>
                <td className="ab-sub">{Object.entries(v.values).filter(([key, value]) => profile.defaults[key as keyof LimitOverrides] !== value)
                  .map(([key, value]) => `${key} ${value}`).join(', ') || 'defaults'}</td>
                <td>{v.version === profile.active ? 'active' : <button type="button" className="ab-chip" onClick={() => activate(v.version)}>Make active</button>}</td>
              </tr>
            ))}</tbody></table>
          </details>
        )}
        <div className="ab-dialog__actions">
          <button type="button" className="ab-chip" onClick={reset} disabled={!changed}>Reset to defaults</button>
          <button type="button" className="ab-chip" onClick={save} disabled={problems.length > 0}>Save and reload</button>
        </div>
      </dialog>
    </>
  );
}
