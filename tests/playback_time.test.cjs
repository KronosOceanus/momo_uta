const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const test = require('node:test');

function playback(opts = {}) {
  const handlers = {};
  const emit = type => { for (const fn of handlers[type] || []) fn(); };
  const au = {
    duration: 10, paused: false, ended: false, playbackRate: 1,
    readyState: 4, src: '/audio/A', lastError: '',
    addEventListener(type, fn) { (handlers[type] ||= []).push(fn); },
    count(type) { return (handlers[type] || []).length; },
    removeEventListener(type, fn) {
      handlers[type] = (handlers[type] || []).filter(x => x !== fn);
    },
    preload() { return Promise.resolve(); },
    play() { this.paused = false; emit('play'); return Promise.resolve(); },
    pause() { this.paused = true; emit('pause'); },
    setLoop() { return Promise.resolve(true); },
    clearLoop() { return Promise.resolve(true); },
    setTransform() { return Promise.resolve(true); },
    resync() { return Promise.resolve(); },
  };
  let current = 0;
  Object.defineProperty(au, 'currentTime', {
    get() { return current; },
    set(v) {
      current = v;
      if (opts.emitSeeked !== false) for (const fn of handlers.seeked || []) fn();
    },
  });
  const ctx = {
    window: {NH: {au, WAVE: null, VIEW_MODE: 'normal', isSelfPlaying: () => false}},
    document: {hidden: false, addEventListener() {}},
    requestAnimationFrame() {}, cancelAnimationFrame() {},
    setTimeout(fn) { if (opts.immediateTimeout) fn(); }, clearTimeout() {},
  };
  vm.runInNewContext(fs.readFileSync('src/momo_player/static/07-playback.js', 'utf8'), ctx);
  return ctx.window.NH;
}

test('playback snapshot is the single time source', () => {
  const nh = playback();
  const snap = nh.playback.snapshot();
  assert.equal(snap.songTime, 0);
  assert.equal(snap.duration, 10);
  assert.equal(snap.playing, true);
});

test('playback seekSong seeks and preserves playing state', async () => {
  const nh = playback();
  const ok = await nh.playback.seekSong(3.5);
  assert.equal(ok, true);
  assert.equal(nh.au.currentTime, 3.5);
  assert.equal(nh.au.paused, false);
});

test('playback seekSong keeps a paused player paused', async () => {
  const nh = playback();
  nh.au.paused = true;
  const ok = await nh.playback.seekSong(4);
  assert.equal(ok, true);
  assert.equal(nh.au.currentTime, 4);
  assert.equal(nh.au.paused, true);
});

test('playback loop and transform delegate to transport', async () => {
  const nh = playback();
  let loop = null, transform = null;
  nh.au.setLoop = (s, e) => { loop = [s, e]; return Promise.resolve(true); };
  nh.au.setTransform = (r, k) => { transform = [r, k]; return Promise.resolve(true); };
  await nh.playback.setLoop(2, 4);
  await nh.playback.setTransform(0.8, -2);
  assert.deepEqual(loop, [2, 4]);
  assert.deepEqual(transform, [0.8, -2]);
});

test('native seek keeps playing when two seeks overlap', async () => {
  const nh = playback();
  const a = nh.playback.seekSong(2);
  const b = nh.playback.seekSong(5);
  await Promise.all([a, b]);
  assert.equal(nh.au.currentTime, 5);
  assert.equal(nh.au.paused, false);
});

test('playback owns toggle, volume, and mute', async () => {
  const nh = playback();
  nh.au.paused = true;
  nh.playback.toggle();
  await Promise.resolve();
  assert.equal(nh.au.paused, false);
  nh.playback.toggle();
  assert.equal(nh.au.paused, true);
  assert.equal(nh.playback.setVolume(0.4), 0.4);
  assert.equal(nh.playback.getVolume(), 0.4);
  assert.equal(nh.playback.setMuted(true), true);
  assert.equal(nh.playback.getMuted(), true);
  assert.equal(nh.playback.toggleMuted(), false);
});

test('playback seek inside loop shifts the loop to the seek target', async () => {
  const nh = playback();
  nh.loop = true;
  nh.au._loop = true;
  nh.au._loopStart = 2;
  nh.au._loopEnd = 4;
  let loop = null;
  nh.au.setLoop = (a, b, f) => { loop = [a, b, f]; return Promise.resolve(true); };
  const ok = await nh.playback.seekSong(3);
  assert.equal(ok, true);
  assert.deepEqual(loop, [3, 5, 3]);
  assert.equal(nh.au.currentTime, 3);
});

test('playback seek clamps target to duration', async () => {
  const nh = playback();
  const ok = await nh.playback.seekSong(999);
  assert.equal(ok, true);
  assert.equal(nh.au.currentTime, 10);
});

test('playback seek removes its seeked listener', async () => {
  const nh = playback();
  const before = nh.au.count('seeked');
  await nh.playback.seekSong(3);
  assert.equal(nh.au.count('seeked'), before);
});

test('playback seek timeout removes the listener', async () => {
  const nh = playback({emitSeeked: false, immediateTimeout: true});
  const before = nh.au.count('seeked');
  const ok = await nh.playback.seekSong(3);
  assert.equal(ok, false);
  assert.equal(nh.au.count('seeked'), before);
});
