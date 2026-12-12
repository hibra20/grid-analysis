import type { BandId } from '../../config/loadingBands.ts';

export interface AcrossColors {
  bands: Record<BandId, string>;
  pos: string;
  neg: string;
  lodf: string;
}

const FALLBACK_LIGHT: AcrossColors = {
  bands: { ok: '#008a45', high: '#8f5a14', light: '#c4642f', clear: '#913f32', severe: '#7a3329' },
  pos: '#c4642f',
  neg: '#287f8d',
  lodf: '#3f6f9a',
};
const FALLBACK_DARK: AcrossColors = {
  bands: { ok: '#4cc38a', high: '#e3a94b', light: '#e99155', clear: '#ea6b5f', severe: '#c94f55' },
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
