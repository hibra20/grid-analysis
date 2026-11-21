import { useCallback, useEffect, useRef, useState } from 'react';

/**
 * Undo and redo for a view made of several small state values.
 *
 * `value` is a snapshot of everything the user can change (it must be JSON-serialisable). A change is recorded as
 * one step once it has been stable for `delay` ms, so typing a search pattern is one step, not one per key.
 * `apply` puts a snapshot back (it sets the real state); the history never limits its length: a step is a few
 * bytes, and the user asked for no limits.
 */
export function useUndoHistory<T>(value: T, apply: (snapshot: T) => void, delay = 400) {
  const key = JSON.stringify(value);
  const past = useRef<T[]>([]);
  const future = useRef<T[]>([]);
  const committed = useRef<T>(value);
  const latest = useRef<T>(value);
  const applyRef = useRef(apply);
  const [sizes, setSizes] = useState({ past: 0, future: 0, pending: false });
  const publish = useCallback(() => setSizes({ past: past.current.length, future: future.current.length, pending: false }), []);

  useEffect(() => {
    latest.current = value;
    applyRef.current = apply;
  });

  useEffect(() => {
    if (JSON.stringify(committed.current) === key) return;
    setSizes((current) => (current.pending ? current : { ...current, pending: true }));
    const timer = window.setTimeout(() => {
      past.current.push(committed.current);
      committed.current = latest.current;
      future.current = [];
      publish();
    }, delay);
    return () => window.clearTimeout(timer);
  }, [key, delay, publish]);

  /** A change that is still waiting for its delay becomes a step now. */
  const flush = useCallback(() => {
    if (JSON.stringify(committed.current) === JSON.stringify(latest.current)) return;
    past.current.push(committed.current);
    committed.current = latest.current;
    future.current = [];
  }, []);

  const restore = useCallback((snapshot: T) => {
    committed.current = snapshot;
    latest.current = snapshot;
    publish();
    applyRef.current(snapshot);
  }, [publish]);

  const undo = useCallback(() => {
    flush();
    const previous = past.current.pop();
    if (previous === undefined) { publish(); return; }
    future.current.push(committed.current);
    restore(previous);
  }, [flush, publish, restore]);

  const redo = useCallback(() => {
    const next = future.current.pop();
    if (next === undefined) return;
    past.current.push(committed.current);
    restore(next);
  }, [restore]);

  return { undo, redo, canUndo: sizes.past > 0 || sizes.pending, canRedo: sizes.future > 0 };
}
