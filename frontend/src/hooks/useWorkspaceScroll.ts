import { useCallback, useEffect, useRef, type RefObject } from 'react';
import { openSection } from '../util/across/acrossScenarios';
import { isWorkspaceId, type WorkspaceId } from '../util/workspaces';

/**
 * Follow the actual scroll container, including layout changes as deferred sections mount. `restore` is the position
 * the page was left at; it wins over the jump to the initial section.
 */
export function useWorkspaceScroll(rootRef: RefObject<HTMLDivElement | null>, initial: WorkspaceId, onActive: (id: WorkspaceId) => void, restore = 0) {
  const pending = useRef<WorkspaceId | null>(initial === 'assessment' || restore > 0 ? null : initial);
  // Held until the user scrolls, clicks or types: the content grows back while charts load.
  const restoreTop = useRef<number | null>(restore > 0 ? restore : null);
  const navigate = useCallback((id: WorkspaceId) => {
    openSection(`workspace-${id}`);
    const root = rootRef.current;
    const target = root?.querySelector<HTMLElement>(`[data-workspace="${id}"]`);
    restoreTop.current = null;
    if (!root || !target) { pending.current = id; return; }
    pending.current = id;
    root.scrollTo({ top: root.scrollTop + target.getBoundingClientRect().top - root.getBoundingClientRect().top, behavior: 'instant' });
  }, [rootRef]);

  useEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    let frame = 0;
    let last: WorkspaceId | null = null;
    const resize = new ResizeObserver(() => schedule());
    const update = () => {
      frame = 0;
      const sections = [...root.querySelectorAll<HTMLElement>('[data-workspace]')];
      for (const section of sections) resize.observe(section);
      if (restoreTop.current !== null && Math.abs(root.scrollTop - restoreTop.current) > 1) root.scrollTo({ top: restoreTop.current, behavior: 'instant' });
      if (pending.current) {
        const target = sections.find((s) => s.dataset.workspace === pending.current);
        if (target) {
          // Deferred content above the destination may grow after a jump. Keep its heading aligned until
          // the next deliberate scroll/pointer/key input, rather than landing in the preceding section.
          const delta = target.getBoundingClientRect().top - root.getBoundingClientRect().top;
          if (Math.abs(delta) > 1) root.scrollTo({ top: root.scrollTop + delta, behavior: 'instant' });
        } else return;
      }
      const line = root.getBoundingClientRect().top + Math.min(96, root.clientHeight * .2);
      let active = sections[0]?.dataset.workspace;
      for (const section of sections) {
        if (section.getBoundingClientRect().top <= line) active = section.dataset.workspace;
      }
      if (root.scrollHeight > root.clientHeight && root.scrollHeight - root.scrollTop - root.clientHeight < 2) {
        active = sections.at(-1)?.dataset.workspace;
      }
      if (isWorkspaceId(active ?? null) && active !== last) {
        last = active as WorkspaceId;
        onActive(last);
      }
    };
    const schedule = () => { if (!frame) frame = requestAnimationFrame(update); };
    const releaseJump = (event: Event) => {
      if (event.target instanceof Node && root.contains(event.target)) { pending.current = null; restoreTop.current = null; }
    };
    const releaseKey = (event: KeyboardEvent) => {
      if (['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', ' '].includes(event.key)) { pending.current = null; restoreTop.current = null; }
    };
    // Window capture runs before chart wheel handlers; those may stop propagation to keep Ctrl for zoom.
    window.addEventListener('wheel', releaseJump, { capture: true, passive: true });
    window.addEventListener('touchstart', releaseJump, { capture: true, passive: true });
    window.addEventListener('pointerdown', releaseJump, { capture: true, passive: true });
    window.addEventListener('keydown', releaseKey, true);
    const mutations = new MutationObserver(schedule);
    mutations.observe(root, { subtree: true, childList: true });
    resize.observe(root);
    root.addEventListener('scroll', schedule, { passive: true });
    schedule();
    return () => {
      cancelAnimationFrame(frame);
      mutations.disconnect();
      resize.disconnect();
      root.removeEventListener('scroll', schedule);
      window.removeEventListener('wheel', releaseJump, true);
      window.removeEventListener('touchstart', releaseJump, true);
      window.removeEventListener('pointerdown', releaseJump, true);
      window.removeEventListener('keydown', releaseKey, true);
    };
  }, [rootRef, onActive]);
  return navigate;
}
