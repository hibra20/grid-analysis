import { lazy, Suspense, useCallback, useEffect, useRef, useState, type MouseEvent } from 'react';
import CoffeeLoader from '../components/ui/CoffeeLoader';
import { PAGES, startHref, windowView, workspaceDefinition, type WorkspaceId } from '../util/workspaces';
import StartPage from './StartPage';

// Nothing of the results is downloaded before a section is opened.
const DashboardPage = lazy(() => import('./DashboardPage'));
/** Marks a history entry pushed by opening a window, so closing it can simply go back. */
const OPENED = 'startWindow';

/** The start timeline and, over it, the window of the section named in the address (?view=…). */
export default function HomePage() {
  const [view, setView] = useState(() => windowView(window.location.search));
  const windowRef = useRef<HTMLDivElement>(null);
  // The filters chosen inside the window stay in the address when it closes.
  const keepSearch = useRef<string | null>(null);

  useEffect(() => {
    const read = () => {
      if (keepSearch.current !== null) {
        window.history.replaceState(window.history.state, '', keepSearch.current);
        keepSearch.current = null;
      }
      setView(windowView(window.location.search));
    };
    window.addEventListener('popstate', read);
    return () => window.removeEventListener('popstate', read);
  }, []);

  const open = useCallback((id: WorkspaceId) => {
    const query = new URLSearchParams(window.location.search);
    query.set('view', id);
    const state = { [OPENED]: true };
    // From one window to the next the entry is replaced: "back" always returns to the timeline.
    if (windowView(window.location.search)) window.history.replaceState(window.history.state, '', `/?${query}`);
    else window.history.pushState(state, '', `/?${query}`);
    setView(id);
  }, []);
  const close = useCallback(() => {
    const target = startHref(window.location.search);
    if (window.history.state?.[OPENED]) {
      keepSearch.current = target;
      window.history.back();
    } else {
      window.history.replaceState(window.history.state, '', target);
      setView(null);
    }
  }, []);
  const select = useCallback((id: WorkspaceId, event: MouseEvent<HTMLAnchorElement>) => {
    // Own pages, and clicks that ask for a new tab, follow the link.
    if (workspaceDefinition(id).page !== 'evaluation' || event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
    event.preventDefault();
    open(id);
  }, [open]);

  // A link to a section of another page (e.g. the map) goes to that page.
  const elsewhere = view && workspaceDefinition(view).page !== 'evaluation' ? view : null;
  useEffect(() => {
    if (elsewhere) window.location.replace(`${PAGES.find((p) => p.id === workspaceDefinition(elsewhere).page)!.path}${window.location.search}`);
  }, [elsewhere]);

  useEffect(() => {
    if (!view) return;
    windowRef.current?.focus({ preventScroll: true });
    const key = (event: KeyboardEvent) => {
      // Escape first belongs to an open dialog, menu or field inside the window.
      if (event.key !== 'Escape' || event.defaultPrevented) return;
      if (event.target instanceof Element && event.target.closest('input,textarea,select,details[open]')) return;
      if (document.querySelector('dialog[open], [aria-modal="true"]:not(.start-window)')) return;
      close();
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [view, close]);

  const shown = view && !elsewhere ? view : null;
  return (
    <>
      <StartPage onSelect={select} onOpen={open} inert={shown !== null} />
      {shown && (
        <div className="start-backdrop" onPointerDown={(event) => { if (event.target === event.currentTarget) close(); }}>
          <div ref={windowRef} className="start-window" role="dialog" aria-modal="true" aria-label={workspaceDefinition(shown).label} tabIndex={-1}>
            <Suspense fallback={<CoffeeLoader minHeight={420} label="Bereich wird geöffnet …" />}>
              <DashboardPage key={shown} section={shown} onOpenSection={open} onClose={close} />
            </Suspense>
          </div>
        </div>
      )}
    </>
  );
}
