import { useEffect, useId, useMemo, useRef, useState, type MouseEvent } from 'react';
import { CircleCheck, CircleHelp, CircleX, LoaderCircle, TriangleAlert } from 'lucide-react';
import { useDataValidation } from '../hooks/useDataValidation';
import { useQualityStrip } from '../hooks/useQualityStrip';
import type { OutageOverview } from '../hooks/useOutageManagement';
import { dataQuality, type DataQualityLevel, outageText } from '../util/dataQuality';
import { heatGradient, stripLegend } from '../util/qualityStrip';
import { runProblems } from '../util/resultProvenance';
import { workspaceDefinition, workspaceHref, type PageId, type WorkspaceId } from '../util/workspaces';
import { ValidationReportDialog } from './DataValidationStatus';
import './dataQualityIndicator.css';

const ICONS: Record<DataQualityLevel, typeof CircleCheck> = { ok: CircleCheck, warning: TriangleAlert, critical: CircleX, unknown: CircleHelp };
const MAX_PROBLEMS = 5;
const stepCount = (n: number) => `${n.toLocaleString('de-DE')} ${n === 1 ? 'Zeitschritt' : 'Zeitschritte'}`;
const utcDay = (epoch: number) => new Date(epoch * 1000).toLocaleDateString('de-DE', { timeZone: 'UTC', day: '2-digit', month: '2-digit', year: 'numeric' });

/**
 * Traffic light for the data quality in the dashboard head. It replaces the former separate "Datenstruktur geprüft"
 * chip: the backend validation is one input (see util/dataQuality.ts), the run status of every scenario the other.
 * The state is always shown as icon + text, never by colour alone.
 */
export default function DataQualityIndicator({ overview, page, search, onNavigate }: {
  overview: OutageOverview;
  page: PageId;
  search: string;
  onNavigate?: (id: WorkspaceId) => void;
}) {
  const { report, pending, error } = useDataValidation();
  const scenarios = overview.overview?.scenarios ?? null;
  const resultsError = overview.error;
  const databaseProblem = !!overview.problem;
  const { strip, error: convergenceError } = useQualityStrip(overview.overview);
  const unconfirmed = strip?.unconfirmed ?? null;
  const outageFindings = strip?.outage_findings;
  const quality = useMemo(() => dataQuality({ report, pending, error, scenarios, resultsError, databaseProblem, unconfirmed, convergenceError, outageFindings }),
    [report, pending, error, scenarios, resultsError, databaseProblem, unconfirmed, convergenceError, outageFindings]);
  // A strip of earlier results must not colour a database that is now unusable.
  const fill = !databaseProblem && strip ? heatGradient(strip.cells, strip.heat) : null;
  const legend = fill && strip ? stripLegend(strip.steps) : [];
  const timeline = legend.map(entry => `${stepCount(entry.steps)} ${entry.label}`).join(', ');
  const problems = useMemo(() => runProblems(scenarios ?? []), [scenarios]);
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLSpanElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const popoverId = useId();
  const Icon = pending ? LoaderCircle : ICONS[quality.level];
  const { lines } = quality;
  const [, suffix = quality.label] = quality.label.split(' · ');

  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') { setOpen(false); trigger.current?.focus(); } };
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', escape);
    return () => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', escape); };
  }, [open]);

  // Same in-page behaviour as WorkspaceRail: stay on the page, switch the section, move focus to it.
  function follow(event: MouseEvent<HTMLAnchorElement>) {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return;
    setOpen(false);
    if (workspaceDefinition('quality').page === page && onNavigate) {
      event.preventDefault();
      onNavigate('quality');
      requestAnimationFrame(() => {
        const section = document.querySelector<HTMLElement>('[data-workspace="quality"]');
        if (section) { section.tabIndex = -1; section.focus({ preventScroll: true }); }
      });
    }
  }

  return <span ref={root} className="data-quality" data-level={quality.level}>
    <button ref={trigger} type="button" className="data-quality__chip" data-level={quality.level}
      aria-expanded={open} aria-controls={popoverId} aria-haspopup="true"
      data-strip={fill ? '' : undefined}
      style={fill ? { backgroundImage: fill } : undefined}
      aria-label={`${quality.label}. ${lines.join('. ')}${timeline ? `. Zeitverlauf: ${timeline}` : ''}`}
      title={[...lines, ...(timeline ? [`Zeitverlauf: ${timeline}`] : [])].join('\n')}
      onClick={() => setOpen(!open)}>
      <Icon size={15} aria-hidden className={pending ? 'data-quality__spin' : undefined} />
      <span><strong>Datenqualität</strong><span className="data-quality__state"> · {suffix}</span></span>
    </button>
    {open && <div id={popoverId} className="data-quality__popover" role="group" aria-label="Datenqualität im Detail">
      <p className="data-quality__title" data-level={quality.level}><Icon size={16} aria-hidden />{quality.label}</p>
      <ul>{lines.map(line => <li key={line}>{line}</li>)}</ul>
      {!databaseProblem && problems.length > 0 && <ul className="data-quality__problems" aria-label="Auffällige Läufe">
        {problems.slice(0, MAX_PROBLEMS).map(p => <li key={`${p.scenario}|${p.kind}`}>{p.scenario} ({p.kind}): {p.state}</li>)}
        {problems.length > MAX_PROBLEMS && <li>… und {problems.length - MAX_PROBLEMS} weitere</li>}
      </ul>}
      {!databaseProblem && !!outageFindings?.length && <ul className="data-quality__problems" aria-label="Auffällige Freischaltungen">
        {outageFindings.slice(0, MAX_PROBLEMS).map(f => <li key={`${f.scenario}|${f.outage}|${f.finding}`}>{outageText(f)}</li>)}
        {outageFindings.length > MAX_PROBLEMS && <li>… und {outageFindings.length - MAX_PROBLEMS} weitere</li>}
      </ul>}
      {fill && strip?.start != null && strip.end != null && <div className="data-quality__timeline">
        <span className="data-quality__heat" style={{ backgroundImage: fill }} aria-hidden />
        <p className="data-quality__range"><span>{utcDay(strip.start)}</span><span>{utcDay(strip.end - 1)} (UTC)</span></p>
        <p className="data-quality__scale">Grün: keine Probleme. Je mehr Stunden betroffen sind, desto röter. Grau: Konvergenz nicht bekannt.</p>
        <ul className="data-quality__legend" aria-label="Zeitverlauf">
          {legend.map(entry => <li key={entry.state}><i data-state={entry.state} aria-hidden />{entry.label}: {stepCount(entry.steps)}</li>)}
        </ul>
      </div>}
      <div className="data-quality__actions">
        <a href={workspaceHref('quality', search)} onClick={follow}>Zur Datenqualität</a>
        <button type="button" onClick={() => { setOpen(false); dialog.current?.showModal(); }}>Prüfbericht öffnen</button>
      </div>
    </div>}
    <ValidationReportDialog dialogRef={dialog} />
  </span>;
}
