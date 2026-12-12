/** Raw native Multi-Source Intelligence Dashboard data for widgets. No engineering verdicts are inferred here. */
import api from './client';

export interface SweepIndex {
  analysis: string | null;
  status: string | null;
  scenarios: { id: string; case_id: string; name: string;
    sweeps: { id: string; kind: 'n-1' | "(n-1)'"; status: string; reason: string }[] }[];
}

export const gridlens = {
  async sweeps(analysis: string | null, signal?: AbortSignal) {
    return (await api.get<SweepIndex>('/gridlens/sweeps', { params: analysis === null ? {} : { analysis }, signal })).data;
  },
};
