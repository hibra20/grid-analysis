import type { DatabaseProblem } from '../util/databaseProblem';
import { DATABASE_PROBLEM_TITLE, databaseProblemVersions } from '../util/databaseProblem';

/** Why the results cannot be shown, for the user: one sentence, what to do, one button. File, versions and commands
 *  are folded away under "Technische Details". `compact` keeps title and sentence (next to the full notice). */
export default function DatabaseProblemNotice({ problem, compact = false }: { problem: DatabaseProblem; compact?: boolean }) {
  const versions = databaseProblemVersions(problem);
  return <div role="alert" data-testid="database-problem" data-code={problem.code}
    className="grid justify-items-start gap-2 rounded border border-red-500/40 bg-red-500/10 p-4 text-sm text-[var(--grid-text,inherit)]">
    <p className="text-base font-semibold text-[var(--grid-danger,#c62828)]">{DATABASE_PROBLEM_TITLE}</p>
    <p>{problem.message}{!compact && problem.fixes.length > 0 && <> {problem.fixes.join(' ')}</>}</p>
    {!compact && <>
      {/* The database dialog opens on this address (DatabasePicker); the old calculation is dropped with it. */}
      <a className="ab-chip mt-1" href="/?openDatabase=1">Andere Datenbank öffnen</a>
      <details className="text-xs text-[var(--grid-muted)]">
        <summary className="cursor-pointer">Technische Details</summary>
        <ul className="mt-2 grid gap-1">
          {problem.path && <li className="break-all">Datei: <span className="font-mono">{problem.path}</span></li>}
          {versions && <li>Version: {versions}</li>}
          {problem.technical.map(line => <li key={line}>{line}</li>)}
        </ul>
      </details>
    </>}
  </div>;
}
