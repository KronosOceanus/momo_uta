(() => {
  'use strict';

  const REPO = 'KronosOceanus/momo_uta';
  const API = `https://api.github.com/repos/${REPO}/releases/latest`;
  const RELEASES = `https://github.com/${REPO}/releases`;
  const CACHE_KEY = 'momo-uta-release-v1';
  const WIN_REPO = 'KronosOceanus/momo_uta_windows';
  const WIN_API = `https://api.github.com/repos/${WIN_REPO}/releases/latest`;
  const WIN_RELEASES = `https://github.com/${WIN_REPO}/releases`;
  const WIN_CACHE_KEY = 'momo-uta-win-release-v1';
  const CACHE_TTL = 5 * 60 * 1000;
  const PROXY_PRIMARY = 'https://gh-proxy.com/';

  const checksumsEl = document.getElementById('checksums-link');
  const buttons = [...document.querySelectorAll('[data-asset]')];
  const originalLinks = [...document.querySelectorAll('[data-original]')];
  const winButtons = [...document.querySelectorAll('[data-win-asset]')];
  const winOriginalLinks = [...document.querySelectorAll('[data-win-original]')];
  const winChecksumsEl = document.getElementById('win-checksums');

  function readCache(key = CACHE_KEY) {
    try {
      const raw = localStorage.getItem(key);
      if (!raw) return null;
      const cached = JSON.parse(raw);
      if (!cached || !cached.data || Date.now() - cached.at > CACHE_TTL) return null;
      return cached.data;
    } catch (_) {
      return null;
    }
  }

  function writeCache(data, key = CACHE_KEY) {
    try {
      localStorage.setItem(key, JSON.stringify({at: Date.now(), data}));
    } catch (_) {
      // Private mode or a full quota must not break the download links.
    }
  }

  function applyRelease(release) {
    if (!release || !release.tag_name) throw new Error('release has no tag');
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

    for (const link of originalLinks) {
      const asset = assetFor(link.dataset.original);
      link.href = asset?.browser_download_url || latest;
    }

    const checksums = assets.find(item => typeof item.name === 'string' && item.name.endsWith('-checksums.txt'));
    if (checksumsEl) checksumsEl.href = checksums?.browser_download_url || latest;
    writeCache(release);
  }

  function applyWindowsRelease(release) {
    if (!release || !release.tag_name) throw new Error('release has no tag');
    const assets = Array.isArray(release.assets) ? release.assets : [];
    const latest = release.html_url || `${WIN_RELEASES}/latest`;
    const assetFor = key => assets.find(item => typeof item.name === 'string' && item.name.endsWith(`-${key}.zip`));

    for (const button of winButtons) {
      const asset = assetFor(button.dataset.winAsset);
      if (asset?.browser_download_url) {
        button.href = PROXY_PRIMARY + asset.browser_download_url;
        button.dataset.resolved = 'true';
      } else {
        button.href = latest;
      }
    }

    for (const link of winOriginalLinks) {
      const asset = assetFor(link.dataset.winOriginal);
      link.href = asset?.browser_download_url || latest;
    }

    const checksums = assets.find(item => item.name === 'SHA256SUMS.txt'
      || (typeof item.name === 'string' && item.name.endsWith('-checksums.txt')));
    if (winChecksumsEl) winChecksumsEl.href = checksums?.browser_download_url || latest;
    writeCache(release, WIN_CACHE_KEY);
  }

  async function fetchLatest(api = API) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch(api, {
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
    if (!buttons.length) return;
    const cached = readCache();
    if (cached) applyRelease(cached);
    try {
      applyRelease(await fetchLatest(API));
    } catch (_) {
      if (!cached) {
        for (const button of buttons) button.href = `${RELEASES}/latest`;
        if (checksumsEl) checksumsEl.href = `${RELEASES}/latest`;
      }
    }
  }

  async function initWindowsRelease() {
    if (!winButtons.length) return;
    const cached = readCache(WIN_CACHE_KEY);
    if (cached) applyWindowsRelease(cached);
    try {
      applyWindowsRelease(await fetchLatest(WIN_API));
    } catch (_) {
      if (!cached) {
        for (const button of winButtons) button.href = `${WIN_RELEASES}/latest`;
        for (const link of winOriginalLinks) link.href = `${WIN_RELEASES}/latest`;
        if (winChecksumsEl) winChecksumsEl.href = `${WIN_RELEASES}/latest`;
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

  // Right-side section index: native anchor jumps + current-section highlight.
  const pageLinks = [...document.querySelectorAll('[data-page-link]')];
  const pageTargets = pageLinks
    .map(link => ({link, target: document.getElementById(link.dataset.pageLink)}))
    .filter(item => item.target);
  if (pageTargets.length) {
    let activeId = '';
    let ticking = false;
    const updateActiveSection = () => {
      const marker = 96;
      let current = pageTargets[0];
      for (const item of pageTargets) {
        if (item.target.getBoundingClientRect().top <= marker) current = item;
      }
      if (current.link.dataset.pageLink === activeId) return;
      activeId = current.link.dataset.pageLink;
      for (const item of pageTargets) {
        const active = item === current;
        item.link.classList.toggle('active', active);
        if (active) item.link.setAttribute('aria-current', 'location');
        else item.link.removeAttribute('aria-current');
      }
    };
    window.addEventListener('scroll', () => {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(() => {
        ticking = false;
        updateActiveSection();
      });
    }, {passive: true});
    window.addEventListener('resize', updateActiveSection);
    window.addEventListener('load', updateActiveSection);
    window.addEventListener('hashchange', updateActiveSection);
    updateActiveSection();
  }

  initRelease();
  initWindowsRelease();
})();
