import type { N1SweepChoice } from '../../hooks/useN1Sweep';
import CoffeeLoader from '../ui/CoffeeLoader';

/** What stands in place of an n-1 chart while there is no scenario to show. */
export function N1SweepPlaceholder({ choice: { index } }: { choice: N1SweepChoice }) {
  if (!index) return <CoffeeLoader size="md" label="Loading n-1 cases …" />;
  if (index.error) return <div className="ab-empty" role="alert">{index.error}</div>;
  // While PowerFactory's results are still being imported the n-1 sweeps come after every QDS run.
  const importing = index.data?.status === 'importing';
  return <div className="ab-empty" role="status" aria-busy={importing}>{importing
    ? 'The calculation is still being imported: the n-1 results follow after the QDS runs and appear here automatically.'
    : index.data?.scenarios.length
      ? 'No imported n-1 cases match the active case filter.'
      : 'No n-1 results have been imported for this calculation.'}</div>;
}

export function N1SweepNotice({ choice: { replaced, scenarioItem } }: { choice: N1SweepChoice }) {
  return replaced ? <p className="ab-sub" role="status">
    The selected scenario is unavailable in this n-1 view. Showing {scenarioItem?.label}.
  </p> : null;
}

/** Scenario and sweep of an n-1 chart, inside its row of chips. */
export function N1SweepPicker({ choice: { scenario, scenarios, setPicked, available, sweep, setSweep } }: { choice: N1SweepChoice }) {
  return <>
    <select className="ab-control" aria-label="Scenario" value={scenario ?? ''} onChange={(e) => setPicked(e.target.value)}>
      {scenarios.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
    </select>
    <button type="button" className="ab-chip" disabled={!available.some((s) => s.kind === "(n-1)'")} aria-pressed={sweep === "(n-1)'"} onClick={() => setSweep("(n-1)'")}
      title="Contingencies during the planned outages of the scenario">(n-1)' · During the maintenance</button>
    <button type="button" className="ab-chip" disabled={!available.some((s) => s.kind === 'n-1')} aria-pressed={sweep === 'n-1'} onClick={() => setSweep('n-1')}
      title="The same contingencies without the planned outages">n-1 · Without maintenance</button>
  </>;
}

export function N1SweepStatus({ choice: { native, readable } }: { choice: N1SweepChoice }) {
  return <>
    {native?.status === 'incomplete' && <p role="alert">Incomplete n-1 result: {native.reason || 'Some native values or study times are missing.'}</p>}
    {!readable && <p role="status">{native?.status}: {native?.reason || 'No readable native result was stored.'}</p>}
  </>;
}
