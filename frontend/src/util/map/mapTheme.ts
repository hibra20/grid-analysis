/**
 * Dark theme of the network map. The drawing is a Figma export on a white sheet; in the dark theme the sheet takes
 * the app's dark surface instead. No CSS filter is used (an invert filter would shift the voltage hues): the sheet
 * rectangle is marked once so CSS can make it transparent, and the drawing's own dark greys and labels are lightened
 * in OKLab (hue kept) by writing inline styles that are removed again in the light theme.
 */

/** True while the app shows the dark theme (the map reads this when it draws outlines and halos). */
export function mapIsDark(): boolean {
  return typeof document !== 'undefined' && document.documentElement.dataset.gridTheme !== 'light';
}

/** The sheet colour in the dark theme: a CSS variable, so a changed app palette is followed automatically. */
export const DARK_PAPER = 'var(--grid-subpanel)';

type Rgb = [number, number, number];
const NAMED: Record<string, Rgb> = { white: [255, 255, 255], black: [0, 0, 0] };

/** `#rgb`, `#rrggbb`, `#rrggbbaa`, `rgb(r,g,b)`, `white`, `black`; anything else (url(), none, hsl, …) is left alone. */
export function parseColour(value: string): Rgb | null {
  const text = value.trim().toLowerCase();
  if (NAMED[text]) return NAMED[text];
  let match = /^#([\da-f]{3})$/.exec(text);
  if (match) return [...match[1]].map(c => parseInt(c + c, 16)) as Rgb;
  match = /^#([\da-f]{6})(?:[\da-f]{2})?$/.exec(text);
  if (match) return [0, 2, 4].map(i => parseInt(match![1].slice(i, i + 2), 16)) as Rgb;
  match = /^rgba?\(\s*(\d{1,3})[\s,]+(\d{1,3})[\s,]+(\d{1,3})/.exec(text);
  if (match) return [Number(match[1]), Number(match[2]), Number(match[3])].map(c => Math.min(255, c)) as Rgb;
  return null;
}

const toLinear = (c: number) => { const v = c / 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
const fromLinear = (v: number) => { const c = v <= 0.0031308 ? v * 12.92 : 1.055 * v ** (1 / 2.4) - 0.055; return Math.round(Math.min(1, Math.max(0, c)) * 255); };

function toOklab([r, g, b]: Rgb): [number, number, number] {
  const [lr, lg, lb] = [toLinear(r), toLinear(g), toLinear(b)];
  const l = Math.cbrt(0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb);
  const m = Math.cbrt(0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb);
  const s = Math.cbrt(0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb);
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
}
function fromOklab([L, a, b]: [number, number, number]): Rgb {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [fromLinear(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s), fromLinear(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s), fromLinear(-0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s)];
}
const hex = (rgb: Rgb) => '#' + rgb.map(c => c.toString(16).padStart(2, '0')).join('');

/** Colours at or above this OKLab lightness (and nearly colourless) are the drawing's white sheet. */
const PAPER_LIGHTNESS = 0.88;
const PAPER_CHROMA = 0.05;
/** Colours darker than this are lifted to at least `FLOOR` so they stay readable on the dark sheet (>= 3:1). */
const LIFT_BELOW = 0.6;
const FLOOR = 0.58;

/**
 * The colour a drawing colour takes on the dark sheet, or null when it already reads well (or is not a plain colour).
 * White becomes the sheet itself (white fills of symbols stay "hollow", white strokes stay invisible separators);
 * dark greys, navy and black are lifted in lightness with hue and chroma kept.
 */
export function darkDrawingColour(value: string): string | null {
  const rgb = parseColour(value);
  if (!rgb) return null;
  const [L, a, b] = toOklab(rgb);
  if (L >= PAPER_LIGHTNESS && Math.hypot(a, b) < PAPER_CHROMA) return DARK_PAPER;
  if (L >= LIFT_BELOW) return null;
  return hex(fromOklab([FLOOR + (LIFT_BELOW - L) * 0.55, a, b]));
}

export interface ThemableColour { el: SVGElement; prop: 'fill' | 'stroke'; dark: string }

/**
 * Collects, once per drawing and before any result layer exists, every explicit fill/stroke that needs another colour
 * on the dark sheet. Doing it here (not by selector at theme time) keeps the heat, outline and marker layers out.
 */
export function collectThemable(svg: SVGSVGElement): ThemableColour[] {
  const found: ThemableColour[] = [];
  const all: Element[] = [svg, ...svg.querySelectorAll('[fill],[stroke]')];
  for (const el of all) {
    if (el.hasAttribute('data-map-paper')) continue;
    for (const prop of ['fill', 'stroke'] as const) {
      const value = el.getAttribute(prop);
      const dark = value ? darkDrawingColour(value) : null;
      if (dark) found.push({ el: el as SVGElement, prop, dark });
    }
  }
  return found;
}

/** Writes (dark) or removes (light) the inline colours; idempotent, the attributes themselves are never touched. */
export function applyMapTheme(themable: readonly ThemableColour[], isLight: boolean): void {
  for (const { el, prop, dark } of themable) {
    if (isLight) el.style.removeProperty(prop);
    else el.style.setProperty(prop, dark);
  }
}

const WHITE_SHEET = /^(?:#fff(?:fff)?|white|rgb\(\s*255[\s,]+255[\s,]+255\s*\))$/i;

function extent(value: string | null, full: number): number | null {
  if (value === null) return null;
  const text = value.trim();
  if (text.endsWith('%')) return Number.parseFloat(text) / 100 * full;
  const n = Number.parseFloat(text);
  return Number.isFinite(n) ? n : null;
}

/**
 * Marks the white sheet of a Figma export (the first white rectangle that covers the whole view box) with
 * `data-map-paper`, so the dark theme can make it transparent. Other white shapes (symbol interiors, labels) are kept.
 * Returns the marked element.
 */
export function markPaperBackground(svg: SVGSVGElement): SVGRectElement | null {
  const box = (svg.getAttribute('viewBox') ?? '').trim().split(/[\s,]+/).map(Number);
  if (box.length !== 4 || box.some(n => !Number.isFinite(n)) || box[2] <= 0 || box[3] <= 0) return null;
  const [vx, vy, vw, vh] = box;
  let looked = 0;
  for (const rect of svg.querySelectorAll<SVGRectElement>('rect')) {
    if (rect.closest('defs,mask,clipPath,symbol,pattern')) continue;
    if (++looked > 8) break;
    if (!WHITE_SHEET.test((rect.getAttribute('fill') ?? '').trim())) continue;
    const stroke = rect.getAttribute('stroke');
    if (stroke && stroke !== 'none') continue;
    const x = extent(rect.getAttribute('x'), vw) ?? 0, y = extent(rect.getAttribute('y'), vh) ?? 0;
    const width = extent(rect.getAttribute('width'), vw), height = extent(rect.getAttribute('height'), vh);
    if (width === null || height === null) continue;
    if (x <= vx + vw * 0.1 && y <= vy + vh * 0.1 && x + width >= vx + vw * 0.9 && y + height >= vy + vh * 0.9) {
      rect.setAttribute('data-map-paper', '');
      return rect;
    }
  }
  return null;
}
