const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const test = require('node:test');

function makeNativeEngine(fetchImpl) {
  const calls = [];
  const ctx = {
    window: {__MOMO_TOKEN: 't'},
    fetch: fetchImpl || (async (path, opts) => {
      calls.push({path, body: JSON.parse(opts.body), headers: opts.headers});
      const body = calls[calls.length - 1].body;
      return {ok: true, json: async () => ({
        ok: true, state: body.action === 'play' ? 'playing' : 'paused',
        current: body.action === 'seek' ? body.seconds : 0,
        duration: 10, ended: false
      })};
    }),
    setInterval() { return 0; }, clearInterval() {},
    setTimeout() { return 0; }, clearTimeout() {},
  };
  vm.runInNewContext(fs.readFileSync('src/momo_player/static/04-native-audio.js', 'utf8'), ctx);
  return {engine: new ctx.window.NH.NativeAudioEngine(), calls};
}

test('native audio facade loads through the Python bridge', async () => {
  const {engine, calls} = makeNativeEngine();
  assert.equal(engine.isNative, true);
  engine.src = '/audio/abc';
  await engine.preload();
  assert.equal(calls[0].path, '/api/native_audio');
  assert.deepEqual(calls[0].body, {action: 'load', src: '/audio/abc'});
  assert.equal(calls[0].headers['X-Momo-Token'], 't');
  assert.equal(engine.duration, 10);
  assert.equal(engine.readyState, 4);
});

test('native audio facade queues seek and play in order', async () => {
  const {engine, calls} = makeNativeEngine();
  engine.src = '/audio/abc';
  await engine.preload();
  engine.currentTime = 3;
  assert.equal(engine.currentTime, 3);
  await engine.play();
  engine._stopPoll();
  assert.deepEqual(calls.slice(1).map(c => c.body.action), ['seek', 'play']);
});

test('native audio facade interpolates currentTime while playing', () => {
  const {engine} = makeNativeEngine();
  engine._duration = 10; engine._current = 1; engine._playing = true;
  engine._clockAt = engine._now() - 500;
  assert.ok(engine.currentTime >= 1.45 && engine.currentTime <= 1.6);
  engine._playing = false;
  assert.equal(engine.currentTime, 1);
});

test('native audio drops a queued load after the source changes', async () => {
  const {engine, calls} = makeNativeEngine();
  engine.src = '/audio/A';
  const stale = engine.preload();
  engine.src = '/audio/B';
  await stale;
  assert.equal(calls.length, 0);
  await engine.preload();
  assert.equal(calls[0].body.src, '/audio/B');
});

test('native audio pause invalidates a pending play', async () => {
  let release;
  const calls = [];
  const {engine} = makeNativeEngine((path, opts) => new Promise(resolve => {
    const body = JSON.parse(opts.body);
    calls.push({body});
    release = () => resolve({ok: true, json: async () => ({
      ok: true, state: 'paused', current: 0, duration: 10, ended: false
    })});
  }));
  engine.src = '/audio/A';
  const playing = engine.play();
  await Promise.resolve();
  engine.pause();
  release();
  await playing;
  assert.ok(!calls.some(c => c.body.action === 'play'));
  assert.ok(calls.some(c => c.body.action === 'pause'));
});

test('native audio emits error for a missing helper', async () => {
  const {engine} = makeNativeEngine(async () => ({
    ok: false, json: async () => ({ok: false, error: 'helper missing', kind: 'helper_missing'})
  }));
  let errors = 0;
  engine.addEventListener('error', () => { errors++; });
  engine.src = '/audio/A';
  await engine.preload().catch(() => {});
  assert.equal(errors, 1);
  assert.equal(engine.lastError, 'helper missing');
});

test('native audio recovers once by reloading, seeking, and resuming', async () => {
  const {engine, calls} = makeNativeEngine();
  engine.src = '/audio/A';
  await engine.preload();
  await engine.play();
  engine._stopPoll();
  engine._current = 3;
  calls.length = 0;
  const ok = await engine._recover({code: 'helper_dead'});
  assert.equal(ok, true);
  assert.deepEqual(calls.map(c => c.body.action), ['load', 'seek', 'play']);
  assert.equal(calls[0].body.src, '/audio/A');
  assert.ok(calls[1].body.seconds >= 0);
});

test('native audio freezes interpolation and resyncs after visibility changes', async () => {
  const {engine, calls} = makeNativeEngine();
  engine.src = '/audio/A';
  await engine.preload();
  await engine.play();
  engine._stopPoll();
  engine._current = 3;
  calls.length = 0;
  engine.freeze();
  const held = engine.currentTime;
  await new Promise(r => setTimeout(r, 20));
  assert.equal(engine.currentTime, held);
  await engine.resync();
  assert.equal(engine._stale, false);
  assert.equal(calls[0].body.action, 'status');
});

test('native audio sends rate and pitch through the transform command', async () => {
  const {engine, calls} = makeNativeEngine();
  engine.src = '/audio/A';
  await engine.preload();
  await engine.setTransform(0.8, -2);
  const last = calls[calls.length - 1].body;
  assert.equal(last.action, 'transform');
  assert.equal(last.rate, 0.8);
  assert.equal(last.key, -2);
  assert.equal(engine.playbackRate, 0.8);
});

test('native audio sends loop and clear_loop commands', async () => {
  const {engine, calls} = makeNativeEngine();
  engine.src = '/audio/A';
  await engine.preload();
  await engine.setLoop(2, 4);
  assert.equal(calls[calls.length - 1].body.action, 'loop');
  assert.equal(calls[calls.length - 1].body.start, 2);
  assert.equal(calls[calls.length - 1].body.end, 4);
  assert.equal(calls[calls.length - 1].body.from, 2);
  await engine.clearLoop();
  assert.equal(calls[calls.length - 1].body.action, 'clear_loop');
});

test('native audio reapplies transform and loop after reload', async () => {
  const {engine, calls} = makeNativeEngine();
  engine.src = '/audio/A';
  await engine.preload();
  await engine.setTransform(0.8, -2);
  await engine.setLoop(2, 4);
  calls.length = 0;
  engine._ready = 0;
  await engine.preload();
  const actions = calls.map(c => c.body.action);
  assert.deepEqual(actions.slice(0, 3), ['load', 'transform', 'loop']);
  assert.equal(calls[1].body.rate, 0.8);
  assert.equal(calls[1].body.key, -2);
  assert.equal(calls[2].body.start, 2);
  assert.equal(calls[2].body.end, 4);
});

test('native audio recovery reapplies transform and loop', async () => {
  const {engine, calls} = makeNativeEngine();
  engine.src = '/audio/A';
  await engine.preload();
  await engine.setTransform(0.8, -2);
  await engine.setLoop(2, 4);
  await engine.play();
  engine._stopPoll();
  engine._current = 3;
  calls.length = 0;
  const ok = await engine._recover({code: 'helper_dead'});
  assert.equal(ok, true);
  const actions = calls.map(c => c.body.action);
  assert.ok(actions.includes('transform'));
  assert.ok(actions.lastIndexOf('loop') > actions.indexOf('seek'));
  assert.equal(calls.filter(c => c.body.action === 'loop').at(-1).body.from, 3);
  assert.equal(actions[actions.length - 1], 'play');
});

test('native audio surfaces seek helper failures', async () => {
  const calls = [];
  const {engine} = makeNativeEngine(async (path, opts) => {
    const body = JSON.parse(opts.body);
    calls.push(body);
    if (body.action === 'seek') {
      return {ok: false, json: async () => ({ok: false, error: 'dead', kind: 'helper_dead'})};
    }
    return {ok: true, json: async () => ({ok: true, state: 'paused', current: 0, duration: 10, ended: false})};
  });
  engine.src = '/audio/A';
  await engine.preload();
  let errors = 0;
  engine.addEventListener('error', () => errors++);
  await assert.rejects(engine.seek(3));
  assert.equal(errors, 1);
  assert.equal(engine.lastError, 'dead');
});

test('native audio surfaces a stopped output engine', () => {
  const {engine} = makeNativeEngine();
  let errors = 0;
  engine.addEventListener('error', () => errors++);
  engine._playing = true;
  engine._apply({state: 'playing', engine: false, current: 1, duration: 10, ended: false});
  assert.equal(engine.paused, true);
  assert.equal(errors, 1);
  assert.match(engine.lastError, /音频输出/);
});

test('native audio request times out and releases the queue', async () => {
  const ctx = {
    window: {__MOMO_TOKEN: 't'},
    fetch: () => new Promise(() => {}),
    setInterval() { return 0; }, clearInterval() {},
    setTimeout(fn) { fn(); return 1; }, clearTimeout() {},
  };
  vm.runInNewContext(fs.readFileSync('src/momo_player/static/04-native-audio.js', 'utf8'), ctx);
  const engine = new ctx.window.NH.NativeAudioEngine();
  await assert.rejects(engine._call('status'), /超时/);
});
