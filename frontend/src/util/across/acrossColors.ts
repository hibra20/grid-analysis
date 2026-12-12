import type { BandId } from '../../config/loadingBands.ts';

export interface AcrossColors {
  bands: Record<BandId, string>;
  pos: string;
  neg: string;
  lodf: string;
}

const FALLBACK_LIGHT: AcrossColors = {
  bands: { ok: '#15803d', high: '#d97706', light: '#c2410c', clear: '#dc2626', severe: '#991b1b' },
  pos: '#c4642f',
  neg: '#287f8d',
  lodf: '#3f6f9a',
};
/** For drawings that stay on a white sheet in both themes (the network map). */
export const LIGHT_ACROSS_COLORS: AcrossColors = FALLBACK_LIGHT;
const FALLBACK_DARK: AcrossColors = {
  bands: { ok: '#34d399', high: '#fbbf24', light: '#fb923c', clear: '#f87171', severe: '#dc2626' },
  pos: '#e99155',
  neg: '#62b6cb',
  lodf: '#62b6cb',
};

/** Reads the per-theme band hues (--ab-*) so charts follow the light/dark definition in index.css. */
export function readAcrossColors(isLight: boolean): AcrossColors {
  const FALLBACK = isLight ? FALLBACK_LIGHT : FALLBACK_DARK;
  if (typeof document === 'undefined') return FALLBACK;
  const el = document.querySelector('.across-scope') ?? document.documentElement;
  const style = getComputedStyle(el);
  const read = (name: string, fallback: string) => style.getPropertyValue(name).trim() || fallback;
  return {
    bands: {
      ok: read('--ab-ok', FALLBACK.bands.ok),
      high: read('--ab-high', FALLBACK.bands.high),
      light: read('--ab-light', FALLBACK.bands.light),
      clear: read('--ab-clear', FALLBACK.bands.clear),
      severe: read('--ab-severe', FALLBACK.bands.severe),
    },
    pos: read('--ab-pos', FALLBACK.pos),
    neg: read('--ab-neg', FALLBACK.neg),
    lodf: read('--ab-lodf', FALLBACK.lodf),
  };
}

/** #RRGGBB + alpha (0..1) → #RRGGBBAA. Other colour formats are returned unchanged. */
export function withAlpha(color: string, alpha: number): string {
  if (!/^#[0-9a-f]{6}$/i.test(color)) return color;
  return color + Math.round(Math.min(Math.max(alpha, 0), 1) * 255).toString(16).padStart(2, '0');
}

export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c] as string));
}
