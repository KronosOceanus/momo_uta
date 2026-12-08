(() => {
  'use strict';

  const REPO = 'KronosOceanus/momo_uta';
  const API = `https://api.github.com/repos/${REPO}/releases/latest`;
  const RELEASES = `https://github.com/${REPO}/releases`;
  const CACHE_KEY = 'momo-uta-release-v1';
  const CACHE_TTL = 5 * 60 * 1000;
  const PROXY_PRIMARY = 'https://gh-proxy.com/';
  const PROXY_FALLBACK = 'https://ghfast.top/';

  const versionEl = document.getElementById('latest-version');
  const statusEl = document.getElementById('download-status');
  const checksumsEl = document.getElementById('checksums-link');
  const buttons = [...document.querySelectorAll('[data-asset]')];
  const fallbackLinks = [...document.querySelectorAll('[data-fallback]')];
  const originalLinks = [...document.querySelectorAll('[data-original]')];

  function setStatus(text) {
    if (!statusEl) return;
    statusEl.textContent = text;
    statusEl.setAttribute('aria-live', 'polite');
  }

  function readCache() {
    try {
      const raw = localStorage.getItem(CACHE_KEY);
      if (!raw) return null;
      const cached = JSON.parse(raw);
      if (!cached || !cached.data || Date.now() - cached.at > CACHE_TTL) return null;
      return cached.data;
    } catch (_) {
      return null;
    }
  }

  function writeCache(data) {
    try {
      localStorage.setItem(CACHE_KEY, JSON.stringify({at: Date.now(), data}));
    } catch (_) {
      // Private mode or a full quota must not break the download links.
    }
  }

  function applyRelease(release) {
    if (!release || !release.tag_name) throw new Error('release has no tag');
    const version = String(release.tag_name).replace(/^v/i, '');
    if (versionEl) versionEl.textContent = version;
    const assets = Array.isArray(release.assets) ? release.assets : [];
    const latest = release.html_url || `${RELEASES}/latest`;

    const assetFor = key => assets.find(item => typeof item.name === 'string' && item.name.endsWith(`-${key}.dmg`));

    for (const button of buttons) {
      const asset = assetFor(button.dataset.asset);
      if (asset?.browser_download_url) {
        button.href = PROXY_PRIMARY + asset.browser_download_url;
        button.dataset.resolved = 'true';
      } else {
        button.href = latest;
      }
    }

    for (const link of fallbackLinks) {
      const asset = assetFor(link.dataset.fallback);
      link.href = asset?.browser_download_url ? PROXY_FALLBACK + asset.browser_download_url : latest;
    }

    for (const link of originalLinks) {
      const asset = assetFor(link.dataset.original);
      link.href = asset?.browser_download_url || latest;
    }

    const checksums = assets.find(item => typeof item.name === 'string' && item.name.endsWith('-checksums.txt'));
    if (checksumsEl) checksumsEl.href = checksums?.browser_download_url || latest;
    setStatus(`最新版本 v${version} · ${assets.length} 个发布文件 · 主下载已加速`);
    writeCache(release);
  }

  async function fetchLatest() {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch(API, {
        signal: controller.signal,
        headers: {'Accept': 'application/vnd.github+json'},
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return await response.json();
    } finally {
      clearTimeout(timer);
    }
  }

  async function initRelease() {
    if (!buttons.length && !versionEl && !statusEl) return;
    const cached = readCache();
    if (cached) applyRelease(cached);
    try {
      applyRelease(await fetchLatest());
    } catch (_) {
      if (!cached) {
        for (const button of buttons) button.href = `${RELEASES}/latest`;
        if (checksumsEl) checksumsEl.href = `${RELEASES}/latest`;
        setStatus('暂时无法读取最新版本，下载按钮会打开 Releases 页面');
      } else {
        setStatus(`使用缓存版本 v${String(cached.tag_name || '').replace(/^v/i, '')}，更新信息暂不可用`);
      }
    }
  }

  // Mobile navigation
  const navToggle = document.querySelector('.nav-toggle');
  const nav = document.getElementById('site-nav');
  if (navToggle && nav) {
    const close = () => {
      nav.classList.remove('open');
      navToggle.setAttribute('aria-expanded', 'false');
    };
    navToggle.addEventListener('click', () => {
      const open = nav.classList.toggle('open');
      navToggle.setAttribute('aria-expanded', String(open));
    });
    nav.querySelectorAll('a').forEach(link => link.addEventListener('click', close));
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape') close();
    });
  }

  const header = document.querySelector('.site-header');
  if (header) {
    const onScroll = () => header.classList.toggle('scrolled', window.scrollY > 8);
    onScroll();
    window.addEventListener('scroll', onScroll, {passive: true});
  }

  // Theme switcher: use the two palettes from the app, dark by default.
  const root = document.documentElement;
  const themeButton = document.getElementById('theme-toggle');
  const themeIcon = themeButton?.querySelector('.theme-icon');
  const themeLabel = themeButton?.querySelector('.theme-label');
  const themeMeta = document.querySelector('meta[name="theme-color"]');
  const applyTheme = (theme, persist) => {
    const light = theme === 'light';
    root.dataset.theme = light ? 'light' : 'dark';
    if (themeIcon) themeIcon.textContent = light ? '☀' : '☾';
    if (themeLabel) themeLabel.textContent = light ? '日间模式' : '夜间模式';
    if (themeButton) {
      themeButton.setAttribute('aria-label', light ? '切换到夜间模式' : '切换到日间模式');
      themeButton.setAttribute('aria-pressed', String(light));
    }
    if (themeMeta) themeMeta.content = light ? '#f4f2ed' : '#0f1115';
    if (persist) {
      try { localStorage.setItem('momo-site-theme', light ? 'light' : 'dark'); } catch (_) {}
    }
  };
  if (themeButton) {
    let saved = null;
    try { saved = localStorage.getItem('momo-site-theme'); } catch (_) {}
    applyTheme(saved === 'light' ? 'light' : 'dark', false);
    themeButton.addEventListener('click', () => {
      applyTheme(root.dataset.theme === 'light' ? 'dark' : 'light', true);
    });
  }

  initRelease();
})();
