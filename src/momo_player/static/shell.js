import {desktopApi} from './platform/desktop.js';

// One page-lifetime mount. The shell owns the top-level buttons and global error listeners.
export function mountShell({
  initialTheme, configWarning, toolWarning, api, reportClientError, toast, done, flash,
  resetReading, returnToPlaying, invalidateWaveTheme, waveformHasData, drawWave,
  paintTicks, paintTransport,
}) {
  window.addEventListener('error', event => {
    if (event.target && event.target !== window) return;
    const error = event.error;
    reportClientError('js_error', error?.message || event.message, error?.stack);
  });
  window.addEventListener('unhandledrejection', event => {
    const error = event.reason;
    reportClientError('js_rejection', error?.message || String(error || 'unhandled rejection'), error?.stack);
  });

  function applyTheme(theme, persist) {
    const light = theme === 'light';
    const root = document.documentElement;
    if (root?.dataset) root.dataset.theme = light ? 'light' : 'dark';
    invalidateWaveTheme();
    const button = document.getElementById('theme');
    if (button) button.textContent = light ? '☀️ 日间模式' : '🌙 夜间模式';
    if (waveformHasData()) drawWave();
    paintTicks();
    paintTransport();
    if (persist) {
      api('/api/theme', {theme: light ? 'light' : 'dark'}).then(result => {
        if (result?.ok === false) done(result.error || '主题保存失败');
        else if (result?.warning) done(result.warning);
      }).catch(error => done('主题保存失败：' + error.message));
    }
  }

  document.getElementById('resetall').onclick = resetReading;
  const dataButton = document.getElementById('datadir');
  if (dataButton) dataButton.onclick = async () => {
    const desktop = desktopApi();
    if (!desktop?.open_data_dir) {
      done('仅桌面版支持打开数据目录');
      return;
    }
    try {
      const result = await desktop.open_data_dir();
      if (result?.ok === false) done(result.error || '打开数据目录失败');
      else flash('已打开数据目录');
    } catch (error) {
      done('打开数据目录失败：' + error.message);
    }
  };
  const backButton = document.getElementById('backplaying');
  if (backButton) backButton.onclick = returnToPlaying;
  const themeButton = document.getElementById('theme');
  if (themeButton) themeButton.onclick = () => {
    const current = document.documentElement?.dataset?.theme;
    applyTheme(current === 'light' ? 'dark' : 'light', true);
  };
  applyTheme(initialTheme, false);
  if (configWarning) setTimeout(() => toast(configWarning), 300);
  if (toolWarning) setTimeout(() => toast(toolWarning), 500);
}
