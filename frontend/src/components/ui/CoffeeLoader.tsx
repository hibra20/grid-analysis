/*
 * From Uiverse.io by esraaabdel-kareem - https://uiverse.io/esraaabdel-kareem/bad-dragonfly-54
 * MIT License, Copyright (c) esraaabdel-kareem (Esraaelsayed)
 */
import './CoffeeLoader.css';

export type CoffeeSize = 'sm' | 'md' | 'lg';

/** The size that fits the area being filled: a line of a panel, a card, or a whole view. */
const sizeFor = (minHeight: number): CoffeeSize => (minHeight >= 360 ? 'lg' : minHeight >= 160 ? 'md' : minHeight > 0 ? 'sm' : 'md');

/** The one loading indicator of the dashboard. `minHeight` reserves the area, so content does not jump in. */
export default function CoffeeLoader({ label = 'Loading …', size, minHeight = 0 }: {
  label?: string; size?: CoffeeSize; minHeight?: number;
}) {
  const shown = size ?? sizeFor(minHeight);
  return (
    <div className={`coffee-loading coffee-loading--${shown}`} style={minHeight ? { minHeight } : undefined}
      role="status" aria-live="polite" aria-busy="true">
      <div className="coffee-loader" aria-hidden="true">
        <div className="coffee-loader__cup">
          <div className="coffee-loader__handle" />
          <div className="coffee-loader__smoke coffee-loader__smoke--one" />
          <div className="coffee-loader__smoke coffee-loader__smoke--two" />
          <div className="coffee-loader__smoke coffee-loader__smoke--three" />
        </div>
        <div className="coffee-loader__dots">..........................</div>
      </div>
      <p className="coffee-loading__label">{label}</p>
    </div>
  );
}
