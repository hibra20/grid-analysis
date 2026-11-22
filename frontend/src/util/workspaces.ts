export type WorkspaceId = 'assessment' | 'scenarios' | 'outages' | 'loading' | 'voltage' | 'contingencies' | 'redispatch' | 'quality' | 'network' | 'assets' | 'compare' | 'charts';
export type DashboardPageId = 'evaluation' | 'charts';
export interface WorkspaceDefinition { id: WorkspaceId; label: string; shortLabel: string; description: string; page: DashboardPageId }
export const WORKSPACES: readonly WorkspaceDefinition[] = [
  { id: 'assessment', label: 'Overview', shortLabel: 'Overview', description: 'Gesamtbewertung, Kennzahlen und Reporting', page: 'evaluation' },
  { id: 'scenarios', label: 'Szenariokatalog', shortLabel: 'Szenarien', description: 'Berechnungsfälle, Zeitfenster und Netzkonfiguration', page: 'evaluation' },
  { id: 'outages', label: 'Freischaltungsanalyse', shortLabel: 'Freischaltung', description: 'Bewertung und Details der geplanten Freischaltungen', page: 'evaluation' },
  { id: 'compare', label: 'Szenariovergleich', shortLabel: 'Vergleich', description: 'Referenzen, Vergleichsfälle, Matrizen und Detailtabellen', page: 'evaluation' },
  { id: 'loading', label: 'Auslastungsanalyse', shortLabel: 'Auslastung', description: 'Lastprofile, Grenzwerte und Betriebsmittel', page: 'evaluation' },
  { id: 'assets', label: 'Betriebsmitteldetails', shortLabel: 'Assets', description: 'Messgrößen und Zeitreihen einzelner Betriebsmittel', page: 'evaluation' },
  { id: 'network', label: 'Netzzustand', shortLabel: 'Netzzustand', description: 'Netzzustand und Betriebsmittelwerte zum gewählten Zeitpunkt', page: 'evaluation' },
  { id: 'voltage', label: 'Spannungsanalyse', shortLabel: 'Spannung', description: 'Spannungsband und Sammelschienen im Szenariovergleich', page: 'evaluation' },
  { id: 'contingencies', label: 'N-1 & Inselnetze', shortLabel: 'N-1', description: 'Kontingenzen, Inselnetzhinweise und Berechnungsstatus', page: 'evaluation' },
  { id: 'redispatch', label: 'Redispatch-Analyse', shortLabel: 'Redispatch', description: 'Gelieferte Energiemengen, Preise und Kosten', page: 'evaluation' },
  { id: 'quality', label: 'Datenqualität', shortLabel: 'Qualität', description: 'Lastflusskonvergenz je Szenario', page: 'evaluation' },
  { id: 'charts', label: 'Custom Charts', shortLabel: 'Charts', description: 'Mehrere unabhängige Diagramme mit eigener Auswahl', page: 'charts' },
];
export interface NavigationItem { workspace: WorkspaceId; children?: WorkspaceId[] }
export interface NavigationGroup { id: string; label: string; icon: 'overview' | 'scenarios' | 'technical' | 'economy' | 'tools' | 'charts'; items: NavigationItem[] }
export const NAVIGATION_GROUPS: readonly NavigationGroup[] = [
  { id: 'overview', label: 'Übersicht', icon: 'overview', items: [{ workspace: 'assessment' }] },
  { id: 'scenarios', label: 'Szenarien & Netzkonfiguration', icon: 'scenarios', items: [{ workspace: 'scenarios' }, { workspace: 'outages', children: ['compare'] }] },
  { id: 'technical', label: 'Technische Netzanalysen', icon: 'technical', items: [{ workspace: 'loading', children: ['assets', 'network'] }, { workspace: 'voltage' }, { workspace: 'contingencies' }] },
  { id: 'economy', label: 'Wirtschaftlichkeit', icon: 'economy', items: [{ workspace: 'redispatch' }] },
  { id: 'tools', label: 'Daten & Werkzeuge', icon: 'tools', items: [{ workspace: 'quality' }] },
  { id: 'charts', label: 'Custom Charts', icon: 'charts', items: [{ workspace: 'charts' }] },
];
export const PAGES: { id: DashboardPageId; label: string; path: string; description: string }[] = [
  { id: 'evaluation', label: 'Analysen', path: '/', description: 'Technische und wirtschaftliche Auswertungen' },
  { id: 'charts', label: 'Custom Charts', path: '/charts', description: 'Unabhängige Diagramme' },
];
export const workspacesOf = (page: DashboardPageId): readonly WorkspaceDefinition[] => WORKSPACES.filter(w => w.page === page);
export const isWorkspaceId = (value: string | null): value is WorkspaceId => WORKSPACES.some(w => w.id === value);
export const workspaceDefinition = (id: WorkspaceId): WorkspaceDefinition => WORKSPACES.find(w => w.id === id) ?? WORKSPACES[0];
export function workspaceHref(id: WorkspaceId, search: string): string {
  const query = new URLSearchParams(search);
  query.set('view', id);
  return `${workspaceDefinition(id).page === 'charts' ? '/charts' : '/'}?${query}`;
}
