import api from "./client";
import { withCache } from "./cache";
import type { AcrossIndex } from "../util/across/acrossLoad";

/** Tiny shared metadata read. A departing subscriber must not abort another view's request. */
export function scenarioIndex(analysis: string | null, revision: number) {
  return withCache(
    `scenario-index|${analysis}|${revision}`,
    async () =>
      (
        await api.get<AcrossIndex>("/across-scenarios/index", {
          params: analysis === null ? {} : { analysis },
        })
      ).data,
    { ttlMs: 1000 },
  );
}
