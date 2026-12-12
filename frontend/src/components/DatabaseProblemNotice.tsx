import type { DatabaseProblem } from '../util/databaseProblem';
import { databaseProblemTitle, databaseProblemVersions } from '../util/databaseProblem';

/** `compact` keeps title, file and versions (for a place that sits next to the full notice).
 *  Why the results cannot be shown: the database is of another version or not a results file. Names the file, the
 *  versions and the ways out, instead of a generic "could not be loaded". */
export default function DatabaseProblemNotice({ problem, compact = false }: { problem: DatabaseProblem; compact?: boolean }) {
  const versions = databaseProblemVersions(problem);
  return <div role="alert" data-testid="database-problem" data-code={problem.code}
    className="grid gap-2 rounded border border-red-500/40 bg-red-500/10 p-4 text-sm text-[var(--grid-text,inherit)]">
    <p className="font-semibold text-red-400">{databaseProblemTitle(problem)}</p>
    {!compact && <p>{problem.message}</p>}
    <dl className="grid gap-x-4 gap-y-1 text-xs sm:grid-cols-[max-content_1fr]">
      {problem.path && <><dt className="text-[var(--grid-muted)]">Datenbank / Database</dt><dd className="break-all font-mono">{problem.path}</dd></>}
      {versions && <><dt className="text-[var(--grid-muted)]">Version</dt><dd>{versions}</dd></>}
    </dl>
    {!compact && problem.fixes.length > 0 && <div>
      <p className="text-xs font-medium">So geht es weiter · How to fix</p>
      <ol className="mt-1 list-decimal pl-5 text-xs">{problem.fixes.map(fix => <li key={fix}>{fix}</li>)}</ol>
    </div>}
  </div>;
}
