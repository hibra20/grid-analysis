/** Times are stored as Unix seconds. An explicit array also represents gaps and irregular intervals. */
export type SimulationClock = number[] | { start: number; step: number; count: number };

export function expandClock(clock: SimulationClock): number[] {
  return Array.isArray(clock) ? clock : Array.from({ length: clock.count }, (_, i) => clock.start + i * clock.step);
}
