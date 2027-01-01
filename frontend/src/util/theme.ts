export type ThemeMode = 'dark' | 'light' | 'system';

// Not the earlier key 'grid-monitor-theme-mode': every visit saved the former dark default there, chosen or not.
export const THEME_STORAGE_KEY = 'grid-monitor-theme';

export function isThemeMode(value: string | null): value is ThemeMode {
  return value === 'dark' || value === 'light' || value === 'system';
}

export function storedThemeMode(): ThemeMode {
  try {
    const stored = localStorage.getItem(THEME_STORAGE_KEY);
    return isThemeMode(stored) ? stored : 'light';
  } catch {
    const current = document.documentElement.dataset.gridThemeMode ?? null;
    return isThemeMode(current) ? current : 'light';
  }
}

export function applyGridThemeMode(themeMode: ThemeMode): () => void {
  const media = window.matchMedia('(prefers-color-scheme: dark)');

  const applyTheme = () => {
    const resolvedTheme = themeMode === 'system'
      ? (media.matches ? 'dark' : 'light')
      : themeMode;

    document.documentElement.dataset.gridTheme = resolvedTheme;
    document.documentElement.dataset.gridThemeMode = themeMode;
    document.documentElement.style.colorScheme = resolvedTheme;
    document.documentElement.style.backgroundColor = resolvedTheme === 'light' ? '#f0eeeb' : '#070d0f';
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', resolvedTheme === 'light' ? '#f0eeeb' : '#070d0f');
    try { localStorage.setItem(THEME_STORAGE_KEY, themeMode); } catch { /* The current document still retains the selected theme. */ }
  };

  applyTheme();
  if (themeMode !== 'system') return () => {};

  media.addEventListener('change', applyTheme);
  return () => media.removeEventListener('change', applyTheme);
}
