/*
 * From Uiverse.io by esraaabdel-kareem - https://uiverse.io/esraaabdel-kareem/bad-dragonfly-54
 * MIT License, Copyright (c) esraaabdel-kareem (Esraaelsayed)
 */
import './CoffeeLoader.css';

export default function CoffeeLoader({ label = 'Loading database …' }: { label?: string }) {
  return (
    <div className="flex flex-col items-center gap-2 py-4" role="status" aria-live="polite" aria-busy="true">
      <div className="coffee-loader" aria-hidden="true">
        <div className="coffee-loader__cup">
          <div className="coffee-loader__handle" />
          <div className="coffee-loader__smoke coffee-loader__smoke--one" />
          <div className="coffee-loader__smoke coffee-loader__smoke--two" />
          <div className="coffee-loader__smoke coffee-loader__smoke--three" />
        </div>
        <div className="coffee-loader__dots">..........................</div>
      </div>
      <p className="text-center text-sm text-[var(--grid-muted)]">{label}</p>
    </div>
  );
}
