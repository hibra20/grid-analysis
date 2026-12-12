/**
 * Theme-aware colour bundle for ECharts options.
 *
 * Reads the live CSS-variable values from
 * `document.documentElement` (so dark / light / system modes all work)
 * and re-publishes them whenever the user flips the theme toggle.
 *
 * The toggle in DashboardPage sets `documentElement.dataset.gridTheme`,
 * which triggers an attribute mutation; a `MutationObserver` here picks
 * that up and bumps a counter so every consuming chart re-reads its
 * colours and re-renders.
 */
import { useEffect, useState, useMemo } from 'react';

export interface ChartTheme {
  /** Per-series colour wheel. 8 slots, hand-picked for the active theme. */
  palette: string[];
  /** Axis line / tick colour. */
  axis: string;
  /** Split-line / grid colour (slightly more muted than axis). */
  grid: string;
  /** Tooltip + legend label colour. */
  text: string;
  /** Tooltip + legend muted/secondary text. */
  mutedText: string;
  /** Tooltip background. */
  tooltipBg: string;
  /** Tooltip border. */
  tooltipBorder: string;
  /** Interaction accent. */
  primary: string;
  /** Status colours. */
  info: string;
  success: string;
  warning: string;
  danger: string;
  /** A semi-transparent variant of `primary` for soft fills / shadows. */
  primarySoft: string;
  /** True when the resolved theme is "light" (else dark). */
  isLight: boolean;
}

/** Per-mode palettes. Same hues — different saturations for contrast. */
const PALETTE_DARK = [
  '#e5d1b4', '#62b6cb', '#4cc38a', '#e3a94b',
  '#ea6b5f', '#a58ae6', '#3fb8a8', '#8ea5a6',
];
const PALETTE_LIGHT = [
  '#49443c', '#3f6f9a', '#008a45', '#b3873c',
  '#913f32', '#7a5f94', '#4d8a8f', '#756b5e',
];

function cssVar(name: string, fallback: string): string {
  if (typeof window === 'undefined') return fallback;
  const value = getComputedStyle(document.documentElement)
    .getPropertyValue(name)
    .trim();
  return value || fallback;
}

/** Opaque panel colour (`--grid-surface`) for chart chrome such as data-zoom tracks and marker fills. */
export function readChartSurface(isLight: boolean): string {
  return cssVar('--grid-surface', isLight ? '#e5e2de' : '#0f191c');
}

function resolveThemeIsLight(): boolean {
  if (typeof document === 'undefined') return false;
  const mode = document.documentElement.dataset.gridTheme;
  return mode === 'light';
}

function buildTheme(): ChartTheme {
  const isLight = resolveThemeIsLight();
  return {
    palette: isLight ? PALETTE_LIGHT : PALETTE_DARK,
    axis: cssVar('--grid-border', isLight ? '#d4cfc8' : '#2a4749'),
    grid: cssVar('--grid-border-soft', isLight ? '#e2ded8' : '#1d3335'),
    text: cssVar('--grid-text-soft', isLight ? '#625c53' : '#cbd8d8'),
    mutedText: cssVar('--grid-muted', isLight ? '#756b5e' : '#8ea5a6'),
    tooltipBg: cssVar('--grid-surface-strong', isLight ? '#e5e2de' : '#0f191c'),
    tooltipBorder: cssVar('--grid-border', isLight ? '#d4cfc8' : '#2a4749'),
    primary: cssVar('--grid-primary', isLight ? '#49443c' : '#e5d1b4'),
    info: cssVar('--grid-info', isLight ? '#3f6f9a' : '#62b6cb'),
    success: cssVar('--grid-success', isLight ? '#008a45' : '#4cc38a'),
    warning: cssVar('--grid-warning', isLight ? '#8f5a14' : '#e3a94b'),
    danger: cssVar('--grid-danger', isLight ? '#913f32' : '#ea6b5f'),
    // Translucent variant for glows / area fills. Keep alpha low so it
    // doesn't dominate against either background.
    primarySoft: cssVar('--grid-primary-soft', isLight ? '#d4cfc8' : '#1d3335'),
    isLight,
  };
}

export function useChartTheme(): ChartTheme {
  // We re-bump this counter on any change to <html data-grid-theme>,
  // which forces buildTheme() to re-evaluate via the memo dep.
  const [version, setVersion] = useState(0);

  useEffect(() => {
    const observer = new MutationObserver(() => setVersion((v) => v + 1));
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['data-grid-theme', 'class'],
    });
    return () => observer.disconnect();
  }, []);

  return useMemo(() => {
    // `version` is used as an opaque "bump" trigger from the
    // MutationObserver above. Touch it so the linter doesn't strip
    // it from the dep array.
    void version;
    return buildTheme();
  }, [version]);
}
