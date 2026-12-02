import api from './client';

export interface GraphColumn { name: string; type: string; key: boolean }
export interface GraphNode { id: string; group: string; columns: GraphColumn[]; indexes: number; rows: number; exact: boolean }
export interface GraphEdge { from: string; to: string; columns: string[]; declared: boolean }
export interface DatabaseGraph {
  path: string; name: string; bytes: number | null; layout: number | null;
  nodes: GraphNode[]; edges: GraphEdge[];
  content: { label: string; value: string | number; unit: string }[];
  values: { folder: string; files: number; bytes: number };
}

export async function fetchDatabaseGraph(signal: AbortSignal): Promise<DatabaseGraph> {
  return (await api.get<DatabaseGraph>('/database/graph', { signal })).data;
}
