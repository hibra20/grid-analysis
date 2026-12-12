/**
 * Voltage levels on the network map: the drawing is recoloured by the nominal voltage stored with each element, so
 * the level is readable even when the SVG itself is drawn in one colour. Colours are chosen for the white drawing
 * area; the widths add a second cue (red and green alone are not enough for everybody).
 */
export interface VoltageLevel { id: string; label: string; hint: string; color: string; widthFactor: number }

/** Highest level first; the first entry whose `min` is reached applies. 345 kV (US) counts as extra-high voltage. */
const LEVELS: readonly (VoltageLevel & { min: number })[] = [
  { id: 'ehv', min: 300, label: '380 kV', hint: 'ab 300 kV', color: '#d3262a', widthFactor: 1.5 },
  { id: 'hv220', min: 200, label: '220 kV', hint: '200 – 299 kV', color: '#12843a', widthFactor: 1.25 },
  { id: 'hv110', min: 100, label: '110 kV', hint: '100 – 199 kV', color: '#1769d1', widthFactor: 1 },
  { id: 'mv60', min: 30, label: '30 – 60 kV', hint: '30 – 99 kV', color: '#c86400', widthFactor: 1 },
  { id: 'mv', min: 0, label: 'bis 20 kV', hint: 'unter 30 kV', color: '#7a45d1', widthFactor: 1 },
];

export const VOLTAGE_LEGEND: readonly VoltageLevel[] = LEVELS;

export function voltageLevelOf(kv: number | null | undefined): VoltageLevel | null {
  if (kv == null || !Number.isFinite(kv) || kv <= 0) return null;
  return LEVELS.find(level => kv >= level.min) ?? null;
}

const UNPAINTED = new Set(['none', 'white', '#fff', '#ffffff', 'transparent']);
const BASE_WIDTH = 'data-base-stroke-width';

/**
 * Recolours the drawing per element: strokes (lines, transformers, symbols) and filled shapes (busbars) take the
 * colour of the voltage level. Elements without a stored voltage keep the drawing's own colours. Idempotent.
 */
export function paintVoltageLevels(paints: readonly { all: readonly SVGElement[] }[], elements: readonly (readonly unknown[])[]): void {
  paints.forEach((paint, index) => {
    const level = voltageLevelOf(elements[index]?.[3] as number | null | undefined);
    if (!level) return;
    for (const shape of paint.all) {
      const stroke = shape.getAttribute('stroke');
      if (stroke && stroke !== 'none') {
        shape.style.stroke = level.color;
        const base = shape.getAttribute(BASE_WIDTH) ?? shape.getAttribute('stroke-width');
        if (base !== null) {
          shape.setAttribute(BASE_WIDTH, base);
          const width = parseFloat(base);
          if (Number.isFinite(width)) shape.style.strokeWidth = String(+(width * level.widthFactor).toFixed(2));
        }
      }
      const fill = shape.getAttribute('fill');
      if (fill && !UNPAINTED.has(fill.trim().toLowerCase())) shape.style.fill = level.color;
    }
  });
}
