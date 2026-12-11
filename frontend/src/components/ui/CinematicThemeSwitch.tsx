import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { Moon, Sun } from 'lucide-react';
import type { ThemeMode } from '../../util/theme';

interface CinematicThemeSwitchProps {
  value: ThemeMode;
  onChange: (value: ThemeMode) => void;
  className?: string;
  size?: 'compact' | 'default';
}

interface Particle {
  id: number;
  delay: number;
  duration: number;
}

function currentSystemIsDark() {
  return window.matchMedia('(prefers-color-scheme: dark)').matches;
}

export default function CinematicThemeSwitch({
  value,
  onChange,
  className = '',
  size = 'compact',
}: CinematicThemeSwitchProps) {
  // CSS animations (index.css, .theme-switch*) instead of an animation library; the media query there stops them too.
  const shouldReduceMotion = typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const timeoutRef = useRef<number | null>(null);
  const [mounted, setMounted] = useState(false);
  const [systemIsDark, setSystemIsDark] = useState(false);
  const [particles, setParticles] = useState<Particle[]>([]);
  const [isAnimating, setIsAnimating] = useState(false);

  useEffect(() => {
    setMounted(true);
    setSystemIsDark(currentSystemIsDark());
    const media = window.matchMedia('(prefers-color-scheme: dark)');
    const onChangeMedia = () => setSystemIsDark(media.matches);
    media.addEventListener('change', onChangeMedia);
    return () => {
      media.removeEventListener('change', onChangeMedia);
      if (timeoutRef.current !== null) window.clearTimeout(timeoutRef.current);
    };
  }, []);

  const isDark = mounted && (value === 'dark' || (value === 'system' && systemIsDark));
  const dims = size === 'default'
    ? { track: 'h-11 w-[80px] p-1.5', thumb: 'h-8 w-8', travel: 34, icon: 'h-4 w-4', pad: 'px-3' }
    : { track: 'h-8 w-[58px] p-1', thumb: 'h-6 w-6', travel: 26, icon: 'h-3.5 w-3.5', pad: 'px-2' };

  const particleSet = useMemo<Particle[]>(
    () => [
      { id: 0, delay: 0, duration: 0.52 },
      { id: 1, delay: 0.08, duration: 0.62 },
      { id: 2, delay: 0.16, duration: 0.72 },
    ],
    [],
  );

  const triggerParticles = () => {
    if (shouldReduceMotion) return;
    setParticles(particleSet);
    setIsAnimating(true);
    if (timeoutRef.current !== null) window.clearTimeout(timeoutRef.current);
    timeoutRef.current = window.setTimeout(() => {
      setIsAnimating(false);
      setParticles([]);
    }, 950);
  };

  const handleToggle = () => {
    triggerParticles();
    onChange(isDark ? 'light' : 'dark');
  };

  if (!mounted) {
    return <div className={`inline-block ${className}`}><div className={`${dims.track} rounded-full bg-[var(--grid-control)]`} /></div>;
  }

  return (
    <div className={`inline-block ${className}`}>
      <button
        type="button"
        onClick={handleToggle}
        className={`theme-switch relative flex items-center overflow-hidden rounded-full transition-colors duration-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--grid-primary)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--grid-bg)] ${dims.track}`}
        style={{
          background: 'var(--grid-subpanel)',
          boxShadow: 'inset 0 1px 3px #00000014',
          border: '1px solid var(--grid-border)',
        }}
        aria-label={isDark ? 'Switch to the light theme' : 'Switch to the dark theme'}
        aria-checked={isDark}
        role="switch"
      >
        <div
          aria-hidden
          className={`absolute inset-0 flex items-center justify-between ${dims.pad}`}
          style={{
            color: 'var(--grid-muted)',
          }}
        >
          <Sun className={dims.icon} />
          <Moon className={dims.icon} />
        </div>

        <div
          className={`theme-switch__thumb relative z-10 flex items-center justify-center overflow-hidden rounded-full ${dims.thumb}`}
          style={{
            transform: `translateX(${isDark ? dims.travel : 0}px)`,
            background: 'var(--grid-surface-strong)',
            boxShadow: 'var(--grid-card-shadow)',
            border: '1px solid var(--grid-border)',
          }}
        >
          {isAnimating && particles.map((particle) => (
            <div key={particle.id} className="pointer-events-none absolute inset-0 flex items-center justify-center">
              <div
                className="theme-switch__particle absolute rounded-full"
                style={{
                  width: 10,
                  height: 10,
                  background: 'radial-gradient(circle, var(--grid-primary-soft) 0%, transparent 70%)',
                  '--particle-scale': isDark ? 5.5 : 7,
                  animationDuration: `${particle.duration}s`,
                  animationDelay: `${particle.delay}s`,
                } as CSSProperties}
              />
            </div>
          ))}

          {isDark ? (
            <Moon className={`${dims.icon} relative z-10 text-[var(--grid-primary)]`} />
          ) : (
            <Sun className={`${dims.icon} relative z-10 text-[var(--grid-warning-text)]`} />
          )}
        </div>
      </button>
    </div>
  );
}
