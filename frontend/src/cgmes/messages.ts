/** What the page and the drawing worker tell each other. */
export type View = 'geo' | 'plan';
export type DrawAnswer = { progress: number } | { views: Partial<Record<View, string>> } | { error: string };
