const assert = require('node:assert/strict');
const test = require('node:test');
const {createContext} = require('node:vm');
const {loadModule} = require('./helpers/frontend.cjs');

function loadDemoModule() {
  return loadModule(createContext({}), 'platform/demo-api.js');
}

function cannotCopy() {
  throw new Error('Demo must not serialize owner state');
}

test('the demo bridge is published only on request and follows library readiness', async () => {
  const {createDemoApi, installDemoApi} = await loadDemoModule();
  const target = new EventTarget();
  let items;
  let installs = 0;
  const host = Object.freeze({done() {}});
  target.MomoApp = host;

  installDemoApi(() => {
    installs++;
    return createDemoApi({libraryItems: () => items});
  }, target);
  assert.equal(target.__MOMO_DEMO_API__, undefined);
  assert.equal(installs, 0);

  target.dispatchEvent(new Event('momo:request-demo-api'));
  const api = target.__MOMO_DEMO_API__;
  assert.equal(Object.isFrozen(api), true);
  assert.strictEqual(target.MomoApp, host);
  assert.equal(api.isReady(), false);
  assert.equal(api.chooseSongUid('たぶん'), null);
  items = [];
  assert.equal(api.isReady(), false);
  items = [
    {uid: 'fallback', title: 'first item', toJSON: cannotCopy},
    {uid: 'match', file: 'music/たふ\u3099ん.mp3', toJSON: cannotCopy},
  ];
  assert.equal(api.isReady(), true);
  assert.equal(api.chooseSongUid('たぶん'), 'match');
  assert.equal(api.chooseSongUid('missing'), 'fallback');
  target.dispatchEvent(new Event('momo:request-demo-api'));
  assert.strictEqual(target.__MOMO_DEMO_API__, api);
  assert.equal(installs, 1);
});

test('demo polling uses live song, timeline and loop values with no row copies', async () => {
  const {createDemoApi} = await loadDemoModule();
  const rows = [
    {t: 0, meta: true},
    {t: 8, toJSON: cannotCopy},
    null,
    {t: null},
    {t: 15, toJSON: cannotCopy},
  ];
  Object.defineProperty(rows, 5, {
    configurable: true,
    get() { throw new Error('Second lyric already found'); },
  });
  let viewed;
  let matching = true;
  let time = 10;
  let loopRow = -1;
  const api = createDemoApi({
    viewedSongUid: () => viewed,
    viewMatching: () => matching,
    viewLines: () => rows,
    isMetaLine: row => row.meta,
    lineT: row => row.t,
    idxAt: t => t >= 15 ? 4 : 1,
    readerLineTime: i => rows[i]?.t,
    loopRow: () => loopRow,
    currentSongTime: () => time,
  });

  assert.equal(api.isSongReady('3'), false);
  viewed = 3;
  assert.equal(api.isSongReady('3'), false);
  matching = false;
  assert.equal(api.isSongReady('3'), true);
  assert.equal(api.isSongReady('other'), false);
  assert.equal(api.secondLyricIndex(), 4);
  assert.equal(api.currentLyricIndex(), 1);
  assert.equal(api.readerLineTime(0), 0);
  assert.equal(api.readerLineTime(4), 15);
  assert.equal(api.readerLineTime(16), null);
  assert.equal(api.loopRow(), -1);
  time = 16;
  loopRow = 4;
  assert.equal(api.currentSongTime(), 16);
  assert.equal(api.currentLyricIndex(), 4);
  assert.equal(api.loopRow(), 4);
  rows.length = 4;
  assert.equal(api.secondLyricIndex(), -1);
});

test('demo commands await the underlying action without returning application state', async () => {
  const {createDemoApi} = await loadDemoModule();
  const calls = [];
  const failure = new Error('Playback failed');
  const api = createDemoApi({
    load: async uid => { calls.push(['load', uid]); return {internal: true}; },
    seek: async time => { calls.push(['seek', time]); return true; },
    play: async () => { calls.push(['play']); throw failure; },
    pause: () => { calls.push(['pause']); },
  });

  assert.equal(await api.load('demo'), undefined);
  assert.equal(await api.seek(0), undefined);
  await assert.rejects(api.play(), {message: failure.message});
  api.pause();
  assert.deepEqual(calls, [['load', 'demo'], ['seek', 0], ['play'], ['pause']]);
});
