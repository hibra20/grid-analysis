export type WorkspaceId = 'assessment' | 'scenarios' | 'network' | 'assets' | 'compare' | 'charts';

/** The dashboard's pages: the overall evaluation (filtered by grids, voltage levels and cases) and the charts. */
export type DashboardPageId = 'evaluation' | 'charts';

export interface WorkspaceDefinition {
  id: WorkspaceId;
  label: string;
  shortLabel: string;
  description: string;
  page: DashboardPageId;
}

export const WORKSPACES: readonly WorkspaceDefinition[] = [
  { id: 'assessment', label: 'Assessment', shortLabel: 'Assess', description: 'Verdict, key figures and result quality', page: 'evaluation' },
  { id: 'scenarios', label: 'Scenarios', shortLabel: 'Scenarios', description: 'What each case switches off and when', page: 'evaluation' },
  { id: 'network', label: 'Network', shortLabel: 'Network', description: 'Grid state, voltage and areas', page: 'evaluation' },
  { id: 'compare', label: 'Compare', shortLabel: 'Compare', description: 'Compare scenarios and evidence', page: 'evaluation' },
  { id: 'charts', label: 'Charts', shortLabel: 'Charts', description: 'Build time-series and n-1 charts', page: 'charts' },
  { id: 'assets', label: 'Assets', shortLabel: 'Assets', description: 'One equipment across every scenario', page: 'charts' },
] as const;

export const PAGES: { id: DashboardPageId; label: string; path: string; description: string }[] = [
  { id: 'evaluation', label: 'Evaluation', path: '/', description: 'Overall evaluation of the chosen grids, voltage levels and cases' },
  { id: 'charts', label: 'Charts', path: '/charts', description: 'Your own charts: choose lines, busbars and signals per chart' },
];

export function workspacesOf(page: DashboardPageId): readonly WorkspaceDefinition[] {
  return WORKSPACES.filter((workspace) => workspace.page === page);
}

export function isWorkspaceId(value: string | null): value is WorkspaceId {
  return WORKSPACES.some((workspace) => workspace.id === value);
}

export function workspaceDefinition(id: WorkspaceId): WorkspaceDefinition {
  return WORKSPACES.find((workspace) => workspace.id === id) ?? WORKSPACES[0];
}
