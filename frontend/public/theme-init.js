(() => {
  let mode = 'dark';
  try {
    const saved = localStorage.getItem('grid-monitor-theme-mode');
    if (['light', 'dark', 'system'].includes(saved)) mode = saved;
  } catch {}
  const theme = mode === 'system' ? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light') : mode;
  document.documentElement.dataset.gridTheme = theme;
  document.documentElement.dataset.gridThemeMode = mode;
  document.documentElement.style.colorScheme = theme;
  document.documentElement.style.backgroundColor = theme === 'light' ? '#edf2f5' : '#071019';
})();
