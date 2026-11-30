const assert = require('node:assert/strict');
const vm = require('node:vm');
const test = require('node:test');
const {loadModule} = require('./helpers/frontend.cjs');

async function makeNativeEngine(fetchImpl, timers = {}) {
  const calls = [];
  const intervals = [];
  let now = 0;
  const advanceClock = ms => { now += ms; };
  const {createNativeAudio} = await loadModule(vm.createContext({}), 'playback/native-audio.js');
  const engine = createNativeAudio({
    authHeaders: headers => ({...headers, 'X-Momo-Token': 't'}),
    now: () => now,
    fetch: fetchImpl || (async (path, opts) => {
      calls.push({path, method: opts.method, body: JSON.parse(opts.body), headers: opts.headers});
      const body = calls[calls.length - 1].body;
      return {ok: true, json: async () => ({
        ok: true, state: body.action === 'play' ? 'playing' : 'paused',
        current: body.action === 'seek' ? body.seconds : 0,
        duration: 10, ended: false
      })};
    }),
    setInterval(fn, ms) { const entry={fn,ms,id:intervals.length+1,active:true}; intervals.push(entry); return entry.id; },
    clearInterval(id) { const entry=intervals.find(x=>x.id===id); if(entry) entry.active=false; },
    setTimeout() { return 0; }, clearTimeout() {},
    ...timers,
  });
  return {engine, calls, advanceClock, intervals};
}

test('native audio facade loads through the Python bridge', async () => {
  const {engine, calls} = await makeNativeEngine();
  assert.equal(engine.isNative, true);
  engine.src = '/audio/abc';
  await engine.preload();
  assert.equal(calls[0].path, '/api/native_audio');
  assert.equal(calls[0].method, 'POST');
  assert.deepEqual(calls[0].body, {action: 'load', src: '/audio/abc'});
  assert.deepEqual(calls[0].headers, {'Content-Type': 'application/json', 'X-Momo-Token': 't'});
  assert.equal(engine.duration, 10);
  assert.equal(engine.readyState, 4);
});

test('native audio facade queues seek and play in order', async () => {
  const {engine, calls} = await makeNativeEngine();
  engine.src = '/audio/abc';
  await engine.preload();
  engine.currentTime = 3;
  assert.equal(engine.currentTime, 3);
  await engine.play();
  engine._stopPoll();
  assert.deepEqual(calls.slice(1).map(c => c.body.action), ['seek', 'play']);
});

test('native audio facade interpolates currentTime while playing', async () => {
  const {engine, advanceClock} = await makeNativeEngine();
  engine._duration = 10; engine._current = 1; engine._playing = true;
  engine._clockAt = engine._now();
  advanceClock(500);
  assert.equal(engine.currentTime, 1.5);
  engine._playing = false;
  assert.equal(engine.currentTime, 1);
});

test('native audio drops a queued load after the source changes', async () => {
  const {engine, calls} = await makeNativeEngine();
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
  const {engine} = await makeNativeEngine((path, opts) => new Promise(resolve => {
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
  const {engine} = await makeNativeEngine(async () => ({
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
  const {engine, calls} = await makeNativeEngine();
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
  const {engine, calls, advanceClock} = await makeNativeEngine();
  engine.src = '/audio/A';
  await engine.preload();
  await engine.play();
  engine._stopPoll();
  engine._current = 3;
  calls.length = 0;
  engine.freeze();
  const held = engine.currentTime;
  advanceClock(20);
  assert.equal(engine.currentTime, held);
  await engine.resync();
  assert.equal(engine._stale, false);
  assert.equal(calls[0].body.action, 'status');
});

test('native audio sends rate and pitch through the transform command', async () => {
  const {engine, calls} = await makeNativeEngine();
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
  const {engine, calls} = await makeNativeEngine();
  engine.src = '/audio/A';
  await engine.preload();
  assert.equal(engine.loop, false);
  await engine.setLoop(2, 4);
  assert.deepEqual([engine.loop, engine.loopStart, engine.loopEnd], [true, 2, 4]);
  assert.equal(calls[calls.length - 1].body.action, 'loop');
  assert.equal(calls[calls.length - 1].body.start, 2);
  assert.equal(calls[calls.length - 1].body.end, 4);
  assert.equal(calls[calls.length - 1].body.from, 2);
  await engine.clearLoop();
  assert.deepEqual([engine.loop, engine.loopStart, engine.loopEnd], [false, 0, 0]);
  assert.equal(calls[calls.length - 1].body.action, 'clear_loop');
});

test('native audio reapplies transform and loop after reload', async () => {
  const {engine, calls} = await makeNativeEngine();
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
  const {engine, calls} = await makeNativeEngine();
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
  const {engine} = await makeNativeEngine(async (path, opts) => {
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

test('native audio surfaces a stopped output engine', async () => {
  const {engine} = await makeNativeEngine();
  let errors = 0;
  engine.addEventListener('error', () => errors++);
  engine._playing = true;
  engine._apply({state: 'playing', engine: false, current: 1, duration: 10, ended: false});
  assert.equal(engine.paused, true);
  assert.equal(errors, 1);
  assert.match(engine.lastError, /音频输出/);
});

test('native audio request times out and releases the queue', async () => {
  let timeout;
  let requests = 0;
  const {engine} = await makeNativeEngine(() => {
    if (++requests === 1) return new Promise(() => {});
    return Promise.resolve({ok: true, json: async () => ({duration: 10})});
  }, {
    setTimeout(fn, ms) { assert.equal(ms, 5000); timeout = fn; return 1; },
    clearTimeout(id) { assert.equal(id, 1); timeout = null; },
  });
  engine.src = '/audio/A';
  const pending = engine.preload();
  await Promise.resolve();
  timeout();
  await assert.rejects(pending, {code: 'native_timeout'});
  assert.equal(timeout, null);
  await engine.preload();
  assert.equal(requests, 2);
  assert.equal(engine.readyState, 4);
});

test('native audio applies v1 event batches through the confirmed state reducer', async () => {
  const requests=[];
  const {engine,intervals}=await makeNativeEngine(async (path,opts)=>{
    const body=JSON.parse(opts.body); requests.push(body);
    if(body.action==='events') return {ok:true,json:async()=>({ok:true,epoch:'e1',reset:false,cursor:14,events:[
      {v:1,type:'event',seq:12,event:'current',load_id:1,current:7},
      {v:1,type:'event',seq:14,event:'ended',load_id:1,ended:true},
    ]})};
    const ipc=body.action==='load' ? {v:1,epoch:'e1',seq:10,load_id:1} : {v:1,epoch:'e1',seq:11,load_id:1};
    return {ok:true,json:async()=>({ok:true,ipc,state:'paused',current:2,duration:10,ended:false})};
  });
  let ended=0; engine.addEventListener('ended',()=>ended++);
  engine.src='/audio/A'; await engine.preload();
  const observer=intervals.find(x=>x.active && x.ms===250);
  assert.ok(observer);
  observer.fn(); await new Promise(resolve=>setImmediate(resolve));
  assert.equal(requests.at(-1).action,'events');
  assert.equal(requests.at(-1).after,10);
  assert.equal(engine.currentTime,10);
  assert.equal(engine.ended,true); assert.equal(ended,1);
  assert.equal(engine._poll,0);
});

test('native audio v1 confirms play pause and seek without 100ms polling', async () => {
  const requests=[];
  const {engine,intervals}=await makeNativeEngine(async (path,opts)=>{
    const body=JSON.parse(opts.body); requests.push(body);
    const seq={load:10,play:12,pause:14,seek:16,status:18}[body.action] || 20;
    const state=body.action==='play' ? 'playing' : 'paused';
    return {ok:true,json:async()=>({ok:true,ipc:{v:1,epoch:'e1',seq,load_id:1},
      state,current:body.action==='seek'?body.seconds:0,duration:10,ended:false})};
  });
  const seen=[];
  for(const name of ['play','playing','pause','seeked']) engine.addEventListener(name,()=>seen.push(name));
  engine.src='/audio/A'; await engine.preload();
  assert.equal(engine._eventMode,true);
  assert.equal(intervals.filter(x=>x.active && x.ms===100).length,0);
  await engine.play();
  await engine.pause();
  await engine.seek(4);
  assert.deepEqual(seen,['play','playing','pause','seeked']);
  assert.equal(engine.currentTime,4);
  assert.deepEqual(requests.map(x=>x.action),['load','play','pause','seek']);
});

test('native audio later same-track replies do not leapfrog the event cursor', async () => {
  const requests=[];
  const {engine,intervals}=await makeNativeEngine(async (path,opts)=>{
    const body=JSON.parse(opts.body); requests.push(body);
    return {ok:true,json:async()=>body.action==='events'
      ? {ok:true,epoch:'e1',reset:false,cursor:13,events:[]}
      : {ok:true,ipc:{v:1,epoch:'e1',seq:body.action==='load'?10:12,load_id:1},state:'paused',current:0,duration:10}};
  });
  engine.src='/audio/A'; await engine.preload();
  await engine._call('status',{});
  intervals.find(x=>x.active && x.ms===250).fn();
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(requests.at(-1).after,12);
});

test('native audio ignores old-load events and permits sequence gaps', async () => {
  let batches=0;
  const {engine,intervals}=await makeNativeEngine(async (path,opts)=>{
    const body=JSON.parse(opts.body);
    if(body.action==='events'){
      batches++;
      return {ok:true,json:async()=>({ok:true,epoch:'e1',reset:false,cursor:25,events:[
        {v:1,type:'event',seq:22,event:'current',load_id:77,current:9},
        {v:1,type:'event',seq:25,event:'state',load_id:2,state:'playing'},
      ]})};
    }
    return {ok:true,json:async()=>({ok:true,ipc:{v:1,epoch:'e1',seq:20,load_id:2},state:'paused',current:1,duration:10})};
  });
  engine.src='/audio/A'; await engine.preload();
  intervals.find(x=>x.active && x.ms===250).fn(); await new Promise(resolve=>setImmediate(resolve));
  assert.equal(batches,1);
  const observer=engine._eventObserver;
  assert.equal(observer.cursor,25); assert.equal(observer.lastEvent.event,'state');
});

test('native audio handles event reset baseline and detaches on epoch mismatch', async () => {
  let responses=[
    {ok:true,epoch:'e1',reset:true,events:[],cursor:50},
    {ok:true,epoch:'e2',reset:true,events:[],cursor:0},
  ];
  const {engine,intervals}=await makeNativeEngine(async (path,opts)=>{
    const body=JSON.parse(opts.body);
    if(body.action==='events') return {ok:true,json:async()=>responses.shift()};
    return {ok:true,json:async()=>({ok:true,ipc:{v:1,epoch:'e1',seq:10,load_id:1},state:'paused',current:0,duration:10})};
  });
  engine.src='/audio/A'; await engine.preload();
  let observer=engine._eventObserver;
  intervals.find(x=>x.active && x.ms===250).fn(); await new Promise(resolve=>setImmediate(resolve));
  assert.equal(observer.cursor,50);
  intervals.find(x=>x.active && x.ms===250).fn(); await new Promise(resolve=>setImmediate(resolve));
  assert.equal(engine._eventObserver,null);
  assert.equal(intervals.find(x=>x.id===observer.timer).active,false);
});

test('native audio ignores legacy bridge replies and waits for a loaded epoch after reset', async () => {
  let mode='legacy';
  const {engine,intervals}=await makeNativeEngine(async (path,opts)=>{
    const body=JSON.parse(opts.body);
    if(body.action==='events') return {ok:true,json:async()=>({ok:true,epoch:'old',reset:true,events:[],cursor:0})};
    if(mode==='legacy') return {ok:true,json:async()=>({ok:true,state:'paused',current:0,duration:10})};
    if(mode==='empty') return {ok:true,json:async()=>({ok:true,ipc:{v:1,epoch:'new',seq:1,load_id:null},state:'paused',current:0,duration:10})};
    return {ok:true,json:async()=>({ok:true,ipc:{v:1,epoch:'new',seq:2,load_id:8},state:'paused',current:0,duration:10})};
  });
  engine.src='/audio/A'; await engine.preload();
  assert.equal(engine._eventObserver,null);
  mode='loaded'; await engine._call('load',{src:'/audio/A'});
  let observer=engine._eventObserver; assert.equal(observer.epoch,'new');
  // Simulate a lost epoch and make a null-load reply: it must not attach.
  engine._eventLoad.epochInvalid=true; engine._stopEventObserver(); mode='empty';
  await engine._call('status',{}); assert.equal(engine._eventObserver,null);
});

test('native audio source changes cancel event observer timer and in-flight batch', async () => {
  let release;
  const {engine,intervals}=await makeNativeEngine(async (path,opts)=>{
    const body=JSON.parse(opts.body);
    if(body.action==='events') return new Promise(resolve=>{release=()=>resolve({ok:true,json:async()=>({ok:true,epoch:'e1',reset:false,cursor:11,events:[]})});});
    return {ok:true,json:async()=>({ok:true,ipc:{v:1,epoch:'e1',seq:10,load_id:1},state:'paused',current:0,duration:10})};
  }, {createAbortController:()=>new AbortController()});
  engine.src='/audio/A'; await engine.preload();
  const old=engine._eventObserver, timer=intervals.find(x=>x.id===old.timer);
  const pending=engine._pollEvents(old); await Promise.resolve();
  engine.src='/audio/B';
  assert.equal(timer.active,false); assert.equal(old.abort.signal.aborted,true);
  release(); await pending;
  assert.equal(engine._eventObserver,null);
});

test('native audio aborts a running request when the source changes', async () => {
  const requests = [];
  const {engine} = await makeNativeEngine((path, opts) => {
    const {src} = JSON.parse(opts.body);
    requests.push({src, signal: opts.signal});
    if (src === '/audio/B') {
      return Promise.resolve({ok: true, json: async () => ({duration: 12})});
    }
    return new Promise((_, reject) => {
      opts.signal.addEventListener('abort', () => reject(opts.signal.reason));
    });
  }, {createAbortController: () => new AbortController()});
  engine.src = '/audio/A';
  const stale = engine.preload();
  await Promise.resolve();
  engine.src = '/audio/B';
  await stale;
  assert.equal(requests[0].signal.aborted, true);
  await engine.preload();
  assert.deepEqual(requests.map(r => r.src), ['/audio/A', '/audio/B']);
  assert.equal(engine.duration, 12);
});
