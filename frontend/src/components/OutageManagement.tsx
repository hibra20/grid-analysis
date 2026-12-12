import { useMemo } from 'react';
import { SectionCard } from './across/shared';
import { progressView } from '../util/progress';
import { isSynthetic, provenancePeriod, resultContexts, runProblems } from '../util/resultProvenance';
import type { OutageOverview } from '../hooks/useOutageManagement';
import DatabaseProblemNotice from './DatabaseProblemNotice';
import { databaseProblemTitle } from '../util/databaseProblem';
import { caseDescription } from '../util/across/caseDescription';
/** What the PowerFactory script is doing now, and runs with problems. */
export function RunProgressNotes({ overview }: OutageOverview) {
  const running = overview?.jobs?.find((job) => job.status === 'running' || job.status === 'queued');
  // The script's own note says more than a job (it also covers the reference run and the LODF, where no job
  // exists yet); the job is the fallback for a database written by a script without progress notes.
  const note = progressView(overview?.progress);
  const problems = runProblems(overview?.scenarios ?? []);
  return <>
    {note ? (
      <div className="ab-progress" role={note.tone === 'running' ? 'status' : 'alert'} aria-live="polite" data-tone={note.tone}>
        {note.tone === 'running' && <span className="ab-live" aria-hidden />}
        {note.fraction !== null && <span className="ab-progress__bar" aria-hidden><span style={{ width: `${note.fraction * 100}%` }} /></span>}
        {note.text}
      </div>
    ) : running && (
      <div className="ab-progress" role="status" aria-live="polite">
        <span className="ab-live" aria-hidden />
        PowerFactory is calculating{running.name ? `: ${running.name}` : ''}
      </div>
    )}
    {problems.map((problem) => (
      <div key={problem.scenario + problem.kind} className="ab-progress" role="alert" data-tone="failed">
        {problem.scenario} · {problem.kind} {problem.state}. {problem.note}
      </div>
    ))}
  </>;
}

/** Where the results come from: model, study case, PowerFactory version, data source and period. */
export function CalculationContext({ overview, error, problem = null, scenarioIds, compact = false }: OutageOverview & { scenarioIds: string[]; compact?: boolean }) {
  const scenarios = useMemo(() => {
    const ids = new Set(scenarioIds);
    return overview?.scenarios.filter(scenario => ids.has(scenario.id)) ?? [];
  }, [overview, scenarioIds]);
  const catalog = !scenarioIds.length && !overview?.scenarios.length ? overview?.catalog ?? null : null;
  const contexts = useMemo(() => resultContexts(scenarios, catalog), [scenarios, catalog]);
  const first = contexts[0]?.provenance;
  const summary = contexts.length
    ? [scenarios.length ? `${scenarios.length} ${scenarios.length === 1 ? 'scenario' : 'scenarios'}` : 'Current model', first?.project, first?.study_case].filter(Boolean).join(' · ')
    : problem ? databaseProblemTitle(problem) : error || (overview ? 'No calculation context for this selection' : 'Loading calculation context …');
  const body = (<>
    {contexts.length === 0 && !error && !problem && <p className="ab-sub">{summary}</p>}
    {catalog && <p className="ab-sub">Synchronised calculation context · no saved results</p>}
    {contexts.map(({ provenance: p, count, lastResult }, index) => {
      const synthetic = isSynthetic(p);
      const studyNote = caseDescription(p.study_case_description);
      const fields = [
        { label: 'Model / project', value: p.project || 'Not recorded', path: p.project_path },
        { label: 'Study / study case', value: p.study_case || 'Not recorded', path: p.study_case_path },
        ...(studyNote ? [{ label: 'Study case description', value: studyNote.short, path: studyNote.full }] : []),
        { label: 'PowerFactory-Version', value: synthetic ? 'Not used · synthetic data' : p.powerfactory_version || 'Not recorded' },
        { label: 'Data source', value: synthetic ? 'Dummy QDS · synthetic test data' : p.data_source || 'Not recorded' },
        { label: 'Simulation period', value: provenancePeriod(p.period) },
        ...(p.sample_interval_seconds ? [{ label: 'Time resolution', value: `${p.sample_interval_seconds / 60} minutes` }] : []),
        ...(p.qds_command ? [{ label: 'QDS calculation', value: p.qds_command.name, path: p.qds_command.path }] : []),
        ...(p.operational_scenario ? [{ label: 'Operating scenario', value: p.operational_scenario.name, path: p.operational_scenario.path }] : []),
        ...(p.networks?.length ? [{ label: 'Active grids', value: p.networks.map(grid => grid.name).join(', '), path: p.networks.map(grid => grid.path).join('\n') }] : []),
        ...(p.grid_name_filter ? [{ label: 'Grid filter', value: p.grid_name_filter }] : []),
      ];
      return <div key={index} className="mt-3 border-t border-[var(--grid-border)] pt-3">
        {contexts.length > 1 && <p className="mb-2 text-xs font-semibold">Calculation context {index + 1} · {count} scenarios</p>}
        <dl className="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2 xl:grid-cols-4">
          {fields.map(field => <div key={field.label} className="min-w-0">
            <dt className="text-[11px] text-[var(--grid-muted)]">{field.label}</dt>
            <dd className="mt-0.5 break-words text-xs font-medium" title={field.path}>{field.value}</dd>
          </div>)}
        </dl>
        {lastResult && <p className="mt-3 text-[11px] text-[var(--grid-muted)]">Last saved result: {new Date(lastResult).toLocaleString('en-GB')}</p>}
        {synthetic && <p className="mt-2 text-xs text-[var(--grid-muted)]">Synthetic test model · no PowerFactory calculation.</p>}
      </div>;
    })}
    {overview?.database_path && <p className="mt-3 break-all text-[11px] text-[var(--grid-muted)]" title="Active results database">Database: {overview.database_path}</p>}
    {problem ? <div className="mt-3"><DatabaseProblemNotice problem={problem} compact /></div>
      : error && <p role="alert" className="mt-2 text-sm text-red-400">{error}</p>}
  </>);
  if (!compact) return <SectionCard title="Calculation context" defaultOpen={problem !== null} summary={summary}>{body}</SectionCard>;
  // Small strip: model, study case, PowerFactory version and period in one line; the full context folds out.
  const line = first ? [first.project, first.study_case, first.powerfactory_version && `PowerFactory ${first.powerfactory_version}`, first.period && provenancePeriod(first.period) !== 'Not recorded' ? provenancePeriod(first.period) : null].filter(Boolean).join(' · ') : summary;
  return <details className="ab-context" open={problem !== null || undefined}>
    <summary title="Calculation context: where the results come from"><span className="ab-context__label">Calculation context</span><span className="ab-context__line">{line}</span></summary>
    {body}
  </details>;
}
