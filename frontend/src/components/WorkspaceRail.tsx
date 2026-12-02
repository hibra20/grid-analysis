import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import {
  BarChart3,
  ChevronDown,
  ChevronLeft,
  Coins,
  Command,
  Database,
  Grid2X2,
  Layers3,
  LayoutDashboard,
  Map,
  Moon,
  Network,
  Search,
  ShieldCheck,
  Sun,
} from "lucide-react";
import {
  NAVIGATION_GROUPS,
  WORKSPACES,
  workspaceDefinition,
  workspaceHref,
  type PageId,
  type WorkspaceId,
} from "../util/workspaces";
import { useDataValidation } from "../hooks/useDataValidation";
import { useThemeMode } from "../hooks/useThemeMode";
import {
  LiquidGlassButton,
  LiquidGlassDialog,
  LiquidGlassSurface,
  LiquidGlassTooltip,
} from "./liquid/LiquidGlass";
import LiquidSelectionIndicator from "./liquid/LiquidSelectionIndicator";

const ICONS = {
  intelligence: Grid2X2,
  map: Map,
  overview: LayoutDashboard,
  scenarios: Layers3,
  technical: Network,
  economy: Coins,
  tools: Database,
  charts: BarChart3,
};

/** Central navigation in a floating optical shell. Expanded state does not resize the technical canvas. */
export default function WorkspaceRail({
  page,
  value,
  onChange,
  search,
}: {
  page: PageId;
  value: WorkspaceId | null;
  onChange?: (id: WorkspaceId) => void;
  search?: string;
  mapHref?: string;
}) {
  const [pinned, setExpanded] = useState(false);
  const [hovered, setHovered] = useState(false);
  const [keyboardFocus, setKeyboardFocus] = useState(false);
  const expanded = pinned || hovered || keyboardFocus;
  const [closed, setClosed] = useState<Set<string>>(() => new Set());
  const [find, setFind] = useState(false),
    [query, setQuery] = useState("");
  const [tip, setTip] = useState<{ text: string; x: number; y: number } | null>(
    null,
  );
  const [mode, setMode] = useThemeMode();
  const nav = useRef<HTMLElement>(null),
    root = useRef<HTMLDivElement>(null);
  const validation = useDataValidation();
  const active = value ?? (page === "network" ? "network" : null);
  const selectedGroup = NAVIGATION_GROUPS.find((group) =>
    group.items.some(
      (item) =>
        item.workspace === active ||
        item.children?.includes(active as WorkspaceId),
    ),
  );
  const toggle = useCallback(() => {
    setExpanded(!expanded); setHovered(false); setKeyboardFocus(false);
  }, [expanded]);
  useEffect(() => {
    const key = (event: globalThis.KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.altKey) return;
      const target = event.target as HTMLElement;
      if (target.isContentEditable || target.closest("input,textarea,select"))
        return;
      if (event.key.toLowerCase() === "k") {
        event.preventDefault();
        setFind(true);
      }
      if (event.key === "\\") {
        event.preventDefault();
        toggle();
      }
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [toggle]);
  function keys(event: KeyboardEvent<HTMLElement>) {
    if (event.key === "Escape") {
      setExpanded(false);
      setHovered(false);
      setKeyboardFocus(false);
      return;
    }
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
    const controls = [
      ...(event.currentTarget.querySelectorAll<HTMLElement>("a[href],button") ??
        []),
    ].filter((node) => node.getClientRects().length);
    const i = controls.indexOf(document.activeElement as HTMLElement);
    if (i < 0) return;
    event.preventDefault();
    controls[
      event.key === "Home"
        ? 0
        : event.key === "End"
          ? controls.length - 1
          : (i + (event.key === "ArrowDown" ? 1 : controls.length - 1)) %
            controls.length
    ]?.focus();
  }
  function follow(event: React.MouseEvent<HTMLAnchorElement>, id: WorkspaceId) {
    if (
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey ||
      event.button !== 0
    )
      return;
    setFind(false);
    if (workspaceDefinition(id).page === page && onChange) {
      event.preventDefault();
      onChange(id);
      requestAnimationFrame(() => {
        const section = document.querySelector<HTMLElement>(
          `[data-workspace="${id}"]`,
        );
        if (section) {
          section.tabIndex = -1;
          section.focus({ preventScroll: true });
        }
      });
    }
  }
  const results = WORKSPACES.filter((item) =>
    `${item.label} ${item.shortLabel} ${item.description}`
      .toLocaleLowerCase("de")
      .includes(query.trim().toLocaleLowerCase("de")),
  );
  const status = validation.pending
    ? "Validierung läuft"
    : validation.error || validation.report?.status === "invalid"
      ? "Validierung fehlgeschlagen"
      : validation.report?.warnings
        ? `${validation.report.warnings} Validierungswarnungen`
        : validation.report
          ? "Datenstruktur validiert"
          : "Kein Validierungsbericht";
  return (
    <>
      <div ref={root} className="lp-rail-anchor" data-expanded={expanded}>
        <LiquidGlassSurface
          className="workspace-rail nav-rail lp-rail"
          role="complementary"
          aria-label="Analyse-Navigation"
          onKeyDown={keys}
          onPointerEnter={event => { if (event.pointerType === 'mouse') { setHovered(true); setTip(null); } }}
          onPointerLeave={event => { if (event.pointerType === 'mouse') { setHovered(false); setExpanded(false); setTip(null); } }}
          onFocusCapture={event => { if (event.target.matches(':focus-visible')) setKeyboardFocus(true); }}
          onBlurCapture={event => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setKeyboardFocus(false); }}
        >
          <div className="lp-rail__brand">
            <span className="lp-brand-mark" aria-hidden>
              <Network size={21} />
            </span>
            <span className="lp-rail__text">
              <strong>GridLens</strong>
              <small>Engineering workspace</small>
            </span>
          </div>
          <LiquidGlassButton
            className="lp-rail__toggle"
            aria-label={expanded ? "Sidebar einklappen" : "Sidebar ausklappen"}
            aria-expanded={expanded}
            title="Sidebar · ⌘/Strg + \\"
            onClick={toggle}
          >
            <ChevronLeft size={15} />
          </LiquidGlassButton>
          <LiquidGlassButton
            className="lp-rail__search"
            onClick={() => {
              setQuery("");
              setFind(true);
            }}
            aria-label="Analysebereiche durchsuchen"
            title="Analysebereiche suchen · ⌘/Strg + K"
          >
            <Search size={18} />
            <span className="lp-rail__text">Bereich suchen</span>
            <kbd className="lp-rail__text">⌘ K</kbd>
          </LiquidGlassButton>
          <nav ref={nav} className="lp-rail__nav" aria-label="Analysebereiche">
            <LiquidSelectionIndicator
              container={nav}
              identity={`${active}|${expanded}|${[...closed].join()}`}
            />
            {NAVIGATION_GROUPS.map((group) => {
              const Icon = ICONS[group.icon],
                multiple = group.items.length > 1;
              const isOpen = !closed.has(group.id);
              if (!expanded || !multiple) {
                const id = group.items[0].workspace;
                const selected = expanded
                  ? active === id
                  : selectedGroup?.id === group.id;
                return (
                  <a
                    key={group.id}
                    className="lp-rail__item"
                    href={workspaceHref(id, search ?? window.location.search)}
                    aria-label={group.label}
                    aria-current={selected ? "location" : undefined}
                    data-selected={selected}
                    onPointerEnter={(event) => {
                      if (!expanded && event.pointerType === "mouse") {
                        const box = event.currentTarget.getBoundingClientRect();
                        setTip({
                          text: group.label,
                          x: box.right + 18,
                          y: box.top + 6,
                        });
                      }
                    }}
                    onPointerLeave={() => setTip(null)}
                    onFocus={(event) => {
                      if (!expanded) {
                        const box = event.currentTarget.getBoundingClientRect();
                        setTip({
                          text: group.label,
                          x: box.right + 18,
                          y: box.top + 6,
                        });
                      }
                    }}
                    onBlur={() => setTip(null)}
                    onClick={(event) => {
                      if (
                        !expanded &&
                        multiple &&
                        !event.metaKey &&
                        !event.ctrlKey
                      ) {
                        event.preventDefault();
                        setExpanded(true);
                      } else follow(event, id);
                    }}
                  >
                    <Icon size={19} strokeWidth={1.65} />
                    <span className="lp-rail__text">{group.label}</span>
                  </a>
                );
              }
              return (
                <section key={group.id} className="lp-rail__category">
                  <button
                    type="button"
                    className="lp-rail__category-label"
                    aria-expanded={isOpen}
                    onClick={() =>
                      setClosed((old) => {
                        const next = new Set(old);
                        if (next.has(group.id)) next.delete(group.id);
                        else next.add(group.id);
                        return next;
                      })
                    }
                  >
                    {group.label}
                    <ChevronDown
                      size={13}
                      style={{
                        transform: isOpen ? "rotate(0)" : "rotate(-90deg)",
                      }}
                    />
                  </button>
                  {isOpen && (
                    <div className="lp-rail__submenu">
                      {group.items
                        .flatMap((item) => [
                          item.workspace,
                          ...(item.children ?? []),
                        ])
                        .map((id) => (
                          <a
                            key={id}
                            className="lp-rail__item"
                            data-selected={active === id}
                            aria-current={
                              active === id ? "location" : undefined
                            }
                            href={workspaceHref(
                              id,
                              search ?? window.location.search,
                            )}
                            onClick={(event) => follow(event, id)}
                          >
                            <Icon size={17} strokeWidth={1.6} />
                            <span>{workspaceDefinition(id).shortLabel}</span>
                          </a>
                        ))}
                    </div>
                  )}
                </section>
              );
            })}
          </nav>
          <div className="lp-rail__footer">
            <div
              className="lp-rail__status"
              title={status}
              aria-label={status}
              data-tone={validation.canDisplay ? "ready" : "unknown"}
            >
              <ShieldCheck size={18} />
              <span className="lp-rail__text">{status}</span>
            </div>
            <LiquidGlassButton
              className="lp-rail__theme"
              aria-label="Farbschema wechseln"
              title="Farbschema wechseln"
              onClick={() => setMode(mode === "light" ? "dark" : "light")}
            >
              {mode === "light" ? <Moon size={18} /> : <Sun size={18} />}
              <span className="lp-rail__text">
                {mode === "light" ? "Dunkle Darstellung" : "Helle Darstellung"}
              </span>
              <span
                className="lp-theme-switch lp-rail__text"
                data-on={mode === "dark"}
              />
            </LiquidGlassButton>
            <p className="lp-rail__text lp-rail__local">
              <span />
              Lokale Ergebnisanalyse
            </p>
          </div>
        </LiquidGlassSurface>
      </div>
      {tip && !expanded && !find && <LiquidGlassTooltip {...tip} />}
      {find && (
        <LiquidGlassDialog
          title="Analysebereich öffnen"
          onClose={() => setFind(false)}
        >
          <label className="lp-command-search">
            <Search size={20} />
            <input
              autoFocus
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Szenarien, Auslastung, Netzkarte …"
              aria-label="Analysebereich suchen"
              onKeyDown={(e) => {
                if (e.key === "ArrowDown") {
                  e.preventDefault();
                  e.currentTarget
                    .closest("dialog")
                    ?.querySelector<HTMLElement>(".lp-command-result")
                    ?.focus();
                }
              }}
            />
            <Command size={16} />
          </label>
          <nav
            className="lp-command-results"
            aria-label="Suchergebnisse"
            onKeyDown={keys}
          >
            {results.map((item) => (
              <a
                className="lp-command-result"
                key={item.id}
                href={workspaceHref(item.id, search ?? window.location.search)}
                onClick={(event) => follow(event, item.id)}
              >
                <span>
                  {item.label}
                  <small>{item.description}</small>
                </span>
                <ChevronLeft
                  size={16}
                  style={{ transform: "rotate(180deg)" }}
                />
              </a>
            ))}
            {!results.length && <p>Kein Analysebereich gefunden.</p>}
          </nav>
          <p className="lp-dialog-hint">
            Pfeiltasten zum Navigieren · Enter zum Öffnen · Esc zum Schließen
          </p>
        </LiquidGlassDialog>
      )}
    </>
  );
}
