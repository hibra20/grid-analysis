/** What stays on screen while the next time step loads: the last result of the same context (equipment, filter,
 *  revision), never one of another context. Blanking it on every step of the playback reads as flicker. */
export function heldResult<T>(last: { context: string; data: T } | null, context: string): T | null {
  return last?.context === context ? last.data : null;
}
