export type WorkspaceId = 'assessment' | 'scenarios' | 'loading' | 'voltage' | 'contingencies' | 'redispatch' | 'quality' | 'network' | 'compare' | 'charts';
export type DashboardPageId = 'evaluation' | 'charts';
export type PageId = DashboardPageId | 'network';
export interface WorkspaceDefinition { id: WorkspaceId; label: string; shortLabel: string; description: string; page: PageId }
export const WORKSPACES: readonly WorkspaceDefinition[] = [
  { id: 'scenarios', label: 'Model and scenario information', shortLabel: 'Szenarien', description: 'Berechnungsfälle, Zeitfenster und Netzkonfiguration', page: 'evaluation' },
  { id: 'assessment', label: 'Dashboard', shortLabel: 'Dashboard', description: 'Kennzahlen, Szenarienvergleich und Bewertung gespeicherter Ergebnisse', page: 'evaluation' },
  { id: 'network', label: 'Network Control Room', shortLabel: 'Netzkarte', description: 'Gespeicherte Simulationszustände auf der SVG-Netzkarte', page: 'network' },
  { id: 'loading', label: 'Auslastungsanalyse', shortLabel: 'Auslastung', description: 'Urteile, Verteilungen und betroffene Betriebsmittel', page: 'evaluation' },
  { id: 'voltage', label: 'Spannungsanalyse', shortLabel: 'Spannung', description: 'Spannungsband und Sammelschienen im Szenariovergleich', page: 'evaluation' },
  { id: 'contingencies', label: 'N-1 & Inselnetze', shortLabel: 'N-1', description: 'Kontingenzen, Inselnetzhinweise und Berechnungsstatus', page: 'evaluation' },
  { id: 'redispatch', label: 'Redispatch-Analyse', shortLabel: 'Redispatch', description: 'Gelieferte Energiemengen, Preise und Kosten', page: 'evaluation' },
  { id: 'compare', label: 'Szenariovergleich', shortLabel: 'Vergleich', description: 'Referenzen, Vergleichsfälle, Matrizen und Detailtabellen', page: 'evaluation' },
  { id: 'quality', label: 'Datenqualität', shortLabel: 'Qualität', description: 'Lastflusskonvergenz je Szenario', page: 'evaluation' },
  { id: 'charts', label: 'Custom Charts', shortLabel: 'Charts', description: 'Mehrere unabhängige Diagramme mit eigener Auswahl', page: 'charts' },
];
export interface NavigationItem { workspace: WorkspaceId; children?: WorkspaceId[] }
export interface NavigationGroup { id: string; label: string; icon: 'map' | 'overview' | 'scenarios' | 'technical' | 'economy' | 'tools' | 'charts'; items: NavigationItem[] }
export const NAVIGATION_GROUPS: readonly NavigationGroup[] = [
  { id: 'scenarios', label: 'Szenarien & Netzkonfiguration', icon: 'scenarios', items: [{ workspace: 'scenarios' }] },
  { id: 'overview', label: 'Dashboard', icon: 'overview', items: [{ workspace: 'assessment' }] },
  { id: 'network', label: 'Network Control Room', icon: 'map', items: [{ workspace: 'network' }] },
  { id: 'technical', label: 'Technische Netzanalysen', icon: 'technical', items: [{ workspace: 'loading' }, { workspace: 'voltage' }, { workspace: 'contingencies' }, { workspace: 'compare' }] },
  { id: 'economy', label: 'Wirtschaftlichkeit', icon: 'economy', items: [{ workspace: 'redispatch' }] },
  { id: 'tools', label: 'Daten & Werkzeuge', icon: 'tools', items: [{ workspace: 'quality' }] },
  { id: 'charts', label: 'Custom Charts', icon: 'charts', items: [{ workspace: 'charts' }] },
];
export const PAGES: { id: PageId; label: string; path: string; description: string }[] = [
  { id: 'evaluation', label: 'Dashboard', path: '/', description: 'Technische und wirtschaftliche Auswertungen' },
  { id: 'charts', label: 'Custom Charts', path: '/charts', description: 'Unabhängige Diagramme' },
  { id: 'network', label: 'Netzkarte', path: '/network', description: 'Simulierte Netzzustände' },
];
export const workspacesOf = (page: PageId): readonly WorkspaceDefinition[] => WORKSPACES.filter(w => w.page === page);
export const isWorkspaceId = (value: string | null): value is WorkspaceId => WORKSPACES.some(w => w.id === value);
export const workspaceDefinition = (id: WorkspaceId): WorkspaceDefinition => WORKSPACES.find(w => w.id === id) ?? WORKSPACES[0];
export function workspaceHref(id: WorkspaceId, search: string): string {
  const query = new URLSearchParams(search);
  query.set('view', id);
  return `${PAGES.find(page => page.id === workspaceDefinition(id).page)!.path}?${query}`;
}

/** Keep shared links to the former standalone matrix on the main dashboard, with their scope intact. */
export function legacyIntelligenceHref(pathname: string, search: string, hash = ''): string | null {
  const query = new URLSearchParams(search);
  if (pathname !== '/intelligence' && !(pathname === '/' && query.get('view') === 'intelligence')) return null;
  query.set('view', 'assessment');
  return `/?${query}${hash}`;
}

/** The stations of the start timeline, in reading order. The network map is not one: it keeps its own round button. */
export const START_STATIONS: readonly { id: WorkspaceId; title: string }[] = [
  { id: 'scenarios', title: 'Szenarien' },
  { id: 'assessment', title: 'Zusammenfassung' },
  { id: 'loading', title: 'Auslastung' },
  { id: 'voltage', title: 'Spannung' },
  { id: 'contingencies', title: 'N-1 & Inselnetze' },
  { id: 'compare', title: 'Vergleich' },
  { id: 'redispatch', title: 'Wirtschaftlichkeit' },
  { id: 'quality', title: 'Datenqualität' },
  { id: 'charts', title: 'Custom Charts' },
];
/** The section a link to `/` names; without one the start page stays alone. */
export function windowView(search: string): WorkspaceId | null {
  const view = new URLSearchParams(search).get('view');
  return isWorkspaceId(view) ? view : null;
}
/** The start page with the same calculation and filters. */
export function startHref(search: string): string {
  const query = new URLSearchParams(search);
  query.delete('view');
  return query.size ? `/?${query}` : '/';
}
