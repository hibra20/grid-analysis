// How a page was left: scroll position and which cards were open. The network map and the dashboard are separate
// page loads, so this is kept per tab (sessionStorage): the way back finds the page as it was, a new visit starts
// at the top. Selections and charts are in savedView.ts, filters in the address.

export interface PageView {
  scroll: number;
  /** Card key -> open. Only cards that report their state. */
  sections: Record<string, boolean>;
  /** The last "Collapse" / "Expand" of all cards. */
  bulk?: boolean;
}

const key = (page: string) => `gridlensPageView:${page}`;

function tabStorage(): Storage | null {
  try {
    return typeof sessionStorage === 'undefined' ? null : sessionStorage;
  } catch {
    return null;
  }
}

export function loadPageView(page: string, storage: Storage | null = tabStorage()): PageView {
  try {
    const value = JSON.parse(storage?.getItem(key(page)) ?? 'null') as Partial<PageView> | null;
    return {
      scroll: typeof value?.scroll === 'number' && value.scroll > 0 ? value.scroll : 0,
      sections: value?.sections && typeof value.sections === 'object' ? value.sections : {},
      ...(typeof value?.bulk === 'boolean' ? { bulk: value.bulk } : {}),
    };
  } catch {
    return { scroll: 0, sections: {} };
  }
}

function change(page: string, storage: Storage | null, apply: (view: PageView) => PageView): void {
  try {
    storage?.setItem(key(page), JSON.stringify(apply(loadPageView(page, storage))));
  } catch {
    /* quota / privacy mode — non-fatal */
  }
}

export function saveScroll(page: string, scroll: number, storage: Storage | null = tabStorage()): void {
  change(page, storage, (view) => ({ ...view, scroll }));
}

export function saveSection(page: string, section: string, open: boolean, storage: Storage | null = tabStorage()): void {
  change(page, storage, (view) => ({ ...view, sections: { ...view.sections, [section]: open } }));
}

export function saveBulkSections(page: string, open: boolean, storage: Storage | null = tabStorage()): void {
  change(page, storage, (view) => ({ ...view, sections: {}, bulk: open }));
}

/**
 * The address of the network map, opened from a page whose address is `search`. Every filter travels along, so the
 * map's back link leads to the same view. A map selection left from an earlier visit does not; `picked` sets it.
 */
export function mapLink(search: string, view: string, picked: Record<string, string | null | undefined> = {}): string {
  const query = new URLSearchParams(search);
  for (const name of ['element', 't', 'focus']) query.delete(name);
  query.set('view', view);
  for (const [name, value] of Object.entries(picked)) if (value) query.set(name, value);
  return `/network?${query}`;
}
