const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const test = require('node:test');

function playback() {
  const au = {
    currentTime: 4, duration: 10, paused: false, ended: false, playbackRate: 1,
    lastError: '', addEventListener() {}, setLoop() {}, clearLoop() {},
    setTransform() {}, play() { return Promise.resolve(); }, pause() {},
    resync() { return Promise.resolve(); },
  };
  const ctx = {
    window: {NH: {au, WAVE: null, VIEW_MODE: 'normal', isSelfPlaying: () => false}},
    document: {hidden: false, addEventListener() {}},
    requestAnimationFrame() {}, cancelAnimationFrame() {},
  };
  vm.runInNewContext(fs.readFileSync('src/momo_player/static/07-playback.js', 'utf8'), ctx);
  return ctx.window.NH;
}

test('playback snapshot is the single time source', () => {
  const nh = playback();
  const snap = nh.playback.snapshot();
  assert.equal(snap.songTime, 4);
  assert.equal(snap.duration, 10);
  assert.equal(snap.playing, true);
  assert.equal(nh.playback.currentSongTime(), 4);
});

test('playback seek delegates to seekPrecise', async () => {
  const nh = playback();
  let seen = null;
  nh.seekPrecise = t => { seen = t; return Promise.resolve(true); };
  const ok = await nh.playback.seekSong(3.5);
  assert.equal(ok, true);
  assert.equal(seen, 3.5);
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
