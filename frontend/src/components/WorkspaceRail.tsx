import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import { BarChart3, ChevronDown, ChevronRight, Coins, Database, Layers3, LayoutDashboard, Network, X } from 'lucide-react';
import { NAVIGATION_GROUPS, workspaceDefinition, workspaceHref, type DashboardPageId, type WorkspaceId } from '../util/workspaces';

const ICONS = { overview: LayoutDashboard, scenarios: Layers3, technical: Network, economy: Coins, tools: Database, charts: BarChart3 };
/** Matches the nav-panel-out animation in index.css; the flyout unmounts once it has faded out. */
const CLOSE_MS = 130;
const reducedMotion = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

/**
 * The permanent icon rail of the dashboard (and the network map). Hovering a group icon with a mouse opens its
 * flyout; a click or tap pins it open until Esc, the close button, a click outside or a navigation. Keyboard: Tab or
 * the arrow keys move through icons and links, → enters the flyout, Esc closes it and returns focus to the icon.
 */
export default function WorkspaceRail({ page, value, onChange, search }: {
  /** The page the rail is on; links to another page (or from the map) are ordinary navigations. */
  page: DashboardPageId | 'network';
  value: WorkspaceId | null;
  onChange?: (workspace: WorkspaceId) => void;
  /** Query to keep on links (calculation, filters); defaults to the current address. */
  search?: string;
  mapHref?: string;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [closing, setClosing] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [expanded, setExpanded] = useState<WorkspaceId | null>(null);
  const rail = useRef<HTMLElement>(null);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const panelId = useId();
  const group = NAVIGATION_GROUPS.find(g => g.id === open);

  const show = useCallback((id: string, pin: boolean) => {
    window.clearTimeout(timer.current);
    setClosing(false);
    if (open !== id) {
      // A newly opened group shows the third level that holds the current page, if any.
      const holder = NAVIGATION_GROUPS.find(g => g.id === id)?.items.find(item => value !== null && item.children?.includes(value));
      setExpanded(holder?.workspace ?? null);
      setOpen(id);
    }
    if (pin) setPinned(true);
  }, [open, value]);
  const close = useCallback(() => {
    setPinned(false);
    window.clearTimeout(timer.current);
    if (reducedMotion()) { setOpen(null); setExpanded(null); setClosing(false); return; }
    setClosing(true);
    timer.current = window.setTimeout(() => { setOpen(null); setExpanded(null); setClosing(false); }, CLOSE_MS);
  }, []);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  useEffect(() => {
    if (!open || closing) return;
    const outside = (event: PointerEvent) => { if (!rail.current?.contains(event.target as Node)) close(); };
    // A flyout opened by hover has no focus inside the rail, so Esc is caught on the document as well.
    const escape = (event: globalThis.KeyboardEvent) => {
      if (event.key !== 'Escape' || rail.current?.contains(document.activeElement)) return;
      close();
    };
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', escape);
    return () => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', escape); };
  }, [open, closing, close]);

  function keys(event: KeyboardEvent<HTMLElement>) {
    if (event.key === 'Escape' && open) { event.preventDefault(); trigger.current?.focus(); close(); return; }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      const controls = [...(rail.current?.querySelectorAll<HTMLElement>('button, a[href]') ?? [])].filter(e => e.getClientRects().length);
      const index = controls.indexOf(document.activeElement as HTMLElement);
      if (index >= 0 && controls.length) { event.preventDefault(); controls[(index + (event.key === 'ArrowDown' ? 1 : controls.length - 1)) % controls.length].focus(); }
    }
    if (event.key === 'ArrowRight' && group && (event.target as HTMLElement).classList.contains('nav-rail__trigger')) {
      event.preventDefault(); rail.current?.querySelector<HTMLElement>('.nav-flyout__link')?.focus();
    }
    if (event.key === 'ArrowLeft' && group && (event.target as HTMLElement).closest('.nav-flyout')) { event.preventDefault(); trigger.current?.focus(); }
  }

  function go(id: WorkspaceId) {
    onChange?.(id);
    close();
    // Focus follows the navigation to the destination section, so keyboard and screen reader users land there.
    window.requestAnimationFrame(() => {
      const target = document.querySelector<HTMLElement>(`[data-workspace="${id}"]`);
      if (!target) return;
      if (!target.hasAttribute('tabindex')) target.setAttribute('tabindex', '-1');
      target.focus({ preventScroll: true });
    });
  }

  function destination(id: WorkspaceId) {
    const meta = workspaceDefinition(id);
    return <a className="nav-flyout__link" href={workspaceHref(id, search ?? window.location.search)} aria-current={value === id ? 'location' : undefined}
      onClick={event => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return;
        if (meta.page === page && onChange) { event.preventDefault(); go(id); }
      }}><span>{meta.label}</span><small>{meta.description}</small></a>;
  }

  return <aside className="workspace-rail nav-rail" ref={rail} aria-label="Analyse-Navigation" onKeyDown={keys}
    onPointerLeave={event => { if (event.pointerType === 'mouse' && !pinned && !rail.current?.contains(document.activeElement)) close(); }}
    onBlur={event => {
      // Only a focus move to somewhere else closes; clicking a non-focusable part of the flyout (relatedTarget
      // null) must not, and a click outside is handled by the pointer listener.
      if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget as Node)) close();
    }}>
    <span className="nav-rail__brand" aria-hidden>GL</span>
    <nav className="nav-rail__icons" aria-label="Analysegruppen">
      {NAVIGATION_GROUPS.map(g => {
        const Icon = ICONS[g.icon];
        const active = value !== null && g.items.some(item => item.workspace === value || item.children?.includes(value));
        const isOpen = open === g.id && !closing;
        return <button type="button" key={g.id} aria-label={g.label} title={g.label} className="nav-rail__trigger" data-active={active || undefined}
          aria-expanded={isOpen} aria-controls={isOpen ? panelId : undefined} aria-haspopup="true"
          onPointerEnter={event => { if (event.pointerType === 'mouse' && !pinned) show(g.id, false); }}
          onFocus={event => { trigger.current = event.currentTarget; if (!pinned || open !== g.id) show(g.id, false); }}
          onClick={event => {
            trigger.current = event.currentTarget;
            if (pinned && open === g.id && !closing) close(); else show(g.id, true);
          }}>
          <Icon size={20} strokeWidth={1.7} aria-hidden />
        </button>;
      })}
    </nav>
    {group && <section className="nav-flyout" id={panelId} aria-label={group.label} data-state={closing ? 'closed' : 'open'}
      onPointerDown={() => { if (!pinned) setPinned(true); }}>
      <header><div><span className="workspace-heading__eyebrow">Analysen</span><h2>{group.label}</h2></div>
        <button type="button" className="nav-flyout__close" aria-label="Navigation schließen" onClick={() => { trigger.current?.focus(); close(); }}><X size={17} /></button></header>
      <nav aria-label={`${group.label} – Bereiche`}>
        {group.items.map(item => {
          const showChildren = !!item.children && expanded === item.workspace;
          return <div key={item.workspace} className="nav-flyout__item" onPointerEnter={event => { if (event.pointerType === 'mouse' && item.children) setExpanded(item.workspace); }}>
            <div className="nav-flyout__row">{destination(item.workspace)}{item.children && <button type="button" aria-label={`${workspaceDefinition(item.workspace).label} – Unterbereiche`}
              aria-expanded={showChildren} onClick={() => setExpanded(expanded === item.workspace ? null : item.workspace)}>
              <ChevronDown size={16} style={{ transform: showChildren ? 'rotate(180deg)' : undefined, transition: 'transform 140ms ease' }} /></button>}</div>
            {showChildren && <div className="nav-flyout__children">{item.children!.map(id => <div key={id}><ChevronRight size={13} aria-hidden />{destination(id)}</div>)}</div>}
          </div>;
        })}
      </nav>
      <p className="nav-flyout__hint">Hover öffnet, Klick fixiert · Tab / Pfeiltasten · Esc schließt</p>
    </section>}
  </aside>;
}
