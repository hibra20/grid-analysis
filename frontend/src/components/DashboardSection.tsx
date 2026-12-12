import { Activity, useEffect, useId, type ReactNode } from 'react';
import { ChevronDown } from 'lucide-react';
import { CollapseScopeContext, useCollapsible } from '../hooks/useCollapsible';
import { OPEN_SECTION_EVENT } from '../util/across/acrossScenarios';
import { useInView } from '../hooks/useInView';
import { workspaceDefinition, type WorkspaceId } from '../util/workspaces';

/** Keep the anchor mounted while expensive content waits until the section is near the viewport. */
export default function DashboardSection({ workspace, lazy = false, children }: {
  workspace: WorkspaceId;
  lazy?: boolean;
  children: ReactNode;
}) {
  const meta = workspaceDefinition(workspace);
  const [open, setOpen] = useCollapsible(true, `workspace:${workspace}`);
  const bodyId = useId();
  useEffect(() => {
    const reveal = (event: Event) => { if ((event as CustomEvent<string>).detail === `workspace-${workspace}`) setOpen(true); };
    window.addEventListener(OPEN_SECTION_EVENT, reveal);
    return () => window.removeEventListener(OPEN_SECTION_EVENT, reveal);
  }, [workspace, setOpen]);
  const [ref, inView] = useInView<HTMLElement>({ rootMargin: '300px' });
  return (
    <section ref={ref} id={`workspace-${workspace}`} data-workspace={workspace} aria-labelledby={`heading-${workspace}`} className={`dashboard-section${open ? '' : ' dashboard-section--collapsed'}`}>
      <header className="workspace-heading">
        <div><span className="workspace-heading__eyebrow">Analysis</span><h2 id={`heading-${workspace}`}><button type="button" className="workspace-heading__toggle" aria-expanded={open} aria-controls={bodyId} onClick={() => setOpen(!open)}><ChevronDown size={20} aria-hidden />{meta.label}</button></h2></div>
        <p>{meta.description}</p>
      </header>
      <div id={bodyId} className="workspace-content" hidden={!open}>
        <Activity mode={open ? 'visible' : 'hidden'}>
          <CollapseScopeContext.Provider value={`workspace:${workspace}`}>
            {!lazy || inView ? children : <div className="dashboard-section__placeholder" aria-hidden />}
          </CollapseScopeContext.Provider>
        </Activity>
      </div>
    </section>
  );
}
