export type WorkspaceId = 'intelligence' | 'assessment' | 'scenarios' | 'loading' | 'voltage' | 'contingencies' | 'redispatch' | 'quality' | 'network' | 'compare' | 'charts';
export type DashboardPageId = 'evaluation' | 'charts';
export type PageId = DashboardPageId | 'intelligence' | 'network';
export interface WorkspaceDefinition { id: WorkspaceId; label: string; shortLabel: string; description: string; page: PageId }
export const WORKSPACES: readonly WorkspaceDefinition[] = [
  { id: 'intelligence', label: 'Scenario Intelligence', shortLabel: 'Intelligence', description: 'Szenarien systematisch vergleichen und kritische Ergebnisse untersuchen', page: 'intelligence' },
  { id: 'network', label: 'Network Control Room', shortLabel: 'Netzkarte', description: 'Gespeicherte Simulationszustände auf der SVG-Netzkarte', page: 'network' },
  { id: 'scenarios', label: 'Model and scenario information', shortLabel: 'Szenarien', description: 'Berechnungsfälle, Zeitfenster und Netzkonfiguration', page: 'evaluation' },
  { id: 'assessment', label: 'Overview', shortLabel: 'Overview', description: 'Gesamtbewertung, Kennzahlen und Reporting', page: 'evaluation' },
  { id: 'loading', label: 'Auslastungsanalyse', shortLabel: 'Auslastung', description: 'Urteile, Verteilungen und betroffene Betriebsmittel', page: 'evaluation' },
  { id: 'compare', label: 'Szenariovergleich', shortLabel: 'Vergleich', description: 'Referenzen, Vergleichsfälle, Matrizen und Detailtabellen', page: 'evaluation' },
  { id: 'voltage', label: 'Spannungsanalyse', shortLabel: 'Spannung', description: 'Spannungsband und Sammelschienen im Szenariovergleich', page: 'evaluation' },
  { id: 'contingencies', label: 'N-1 & Inselnetze', shortLabel: 'N-1', description: 'Kontingenzen, Inselnetzhinweise und Berechnungsstatus', page: 'evaluation' },
  { id: 'redispatch', label: 'Redispatch-Analyse', shortLabel: 'Redispatch', description: 'Gelieferte Energiemengen, Preise und Kosten', page: 'evaluation' },
  { id: 'quality', label: 'Datenqualität', shortLabel: 'Qualität', description: 'Lastflusskonvergenz je Szenario', page: 'evaluation' },
  { id: 'charts', label: 'Custom Charts', shortLabel: 'Charts', description: 'Mehrere unabhängige Diagramme mit eigener Auswahl', page: 'charts' },
];
export interface NavigationItem { workspace: WorkspaceId; children?: WorkspaceId[] }
export interface NavigationGroup { id: string; label: string; icon: 'intelligence' | 'map' | 'overview' | 'scenarios' | 'technical' | 'economy' | 'tools' | 'charts'; items: NavigationItem[] }
export const NAVIGATION_GROUPS: readonly NavigationGroup[] = [
  { id: 'intelligence', label: 'Scenario Intelligence', icon: 'intelligence', items: [{ workspace: 'intelligence' }] },
  { id: 'network', label: 'Network Control Room', icon: 'map', items: [{ workspace: 'network' }] },
  { id: 'scenarios', label: 'Szenarien & Netzkonfiguration', icon: 'scenarios', items: [{ workspace: 'scenarios' }] },
  { id: 'overview', label: 'Übersicht', icon: 'overview', items: [{ workspace: 'assessment' }] },
  { id: 'technical', label: 'Technische Netzanalysen', icon: 'technical', items: [{ workspace: 'loading' }, { workspace: 'compare' }, { workspace: 'voltage' }, { workspace: 'contingencies' }] },
  { id: 'economy', label: 'Wirtschaftlichkeit', icon: 'economy', items: [{ workspace: 'redispatch' }] },
  { id: 'tools', label: 'Daten & Werkzeuge', icon: 'tools', items: [{ workspace: 'quality' }] },
  { id: 'charts', label: 'Custom Charts', icon: 'charts', items: [{ workspace: 'charts' }] },
];
export const PAGES: { id: PageId; label: string; path: string; description: string }[] = [
  { id: 'intelligence', label: 'Intelligence', path: '/intelligence', description: 'Szenario-Matrix und kritische Ergebnisse' },
  { id: 'evaluation', label: 'Analysen', path: '/', description: 'Technische und wirtschaftliche Auswertungen' },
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
