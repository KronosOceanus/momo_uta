const assert = require('node:assert/strict');
const test = require('node:test');
const vm = require('node:vm');
const {loadModule} = require('./helpers/frontend.cjs');

async function fixture({source='mix', fetches, job, afterJob, self=false}={}) {
  const context = vm.createContext({Date, setTimeout, clearTimeout, console});
  const module = await loadModule(context, 'waveform.js');
  const noop = () => {};
  const cx = new Proxy({}, {get:(_t, key) => key==='setTransform' ? noop : noop, set:()=>true});
  const canvasEvents={};
  const canvas = {style:{}, getContext:()=>cx, getBoundingClientRect:()=>({left:0,width:500}),
    addEventListener:(name,fn)=>{canvasEvents[name]=fn;}};
  const elements = new Map([['wave', canvas]]);
  const seekButtons=[{dataset:{seek:'10'},onclick:null}];
  const element = id => {
    if(!elements.has(id)) elements.set(id, {textContent:'', classList:{toggle:noop}, onclick:null});
    return elements.get(id);
  };
  const dom = {getElementById:element, querySelectorAll:selector=>selector==='#wavebar [data-seek]'?seekButtons:[],
    createCanvas:()=>({width:0,height:0,getContext:()=>cx}), onResize:noop};
  let uid='u1', generation=0, currentSource=source, currentOffset=0;
  const syncs=[], paints=[], highlights=[], saves=[];
  const view = {songUid:()=>uid, songDuration:()=>12, offset:()=>currentOffset, activeRowTime:()=>0,
    rowTimes:()=>[], navItems:()=>[], selectRow:noop, waveSource:()=>currentSource};
  const requests = {begin:()=>++generation, isCurrent:seq=>seq===generation};
  const got=[];
  const seeks=[];
  const waveform = module.createWaveform({dom, view, playback:{isSelfPlaying:()=>self,
      currentSongTime:()=>5,duration:()=>12,seekPlayback:time=>seeks.push(time)},
    offset:{canEdit:()=>true, set:value=>{currentOffset=value;}, syncModes:()=>syncs.push(1),
      highlightAt:time=>highlights.push(time), save:async (id, offset)=>{saves.push([id,offset]); return {ok:true};}},
    requests, settings:{timeout_s:1, poll_ms:1},
    fetchWave:async (id, src, key)=>{got.push(['get',id,src,key]); return fetches.shift();},
    createWaveJob:async (id, src)=>{got.push(['create',id,src]); const result=await job; afterJob?.(); return result;},
    getWaveJob:async id=>{got.push(['poll',id]); return {id,state:'done',result:{uid:'u1',key:'k1',source:'vocals'}};},
    ui:{fmt:x=>String(x), themeColor:()=>'', inlineEdit:noop, paintTicks:()=>paints.push(1), done:noop},
  });
  waveform.init();
  return {waveform, got, elements, canvasEvents, seekButtons, seeks, syncs, paints, highlights, saves,
    getOffset:()=>currentOffset, setUid:v=>{uid=v;}, setSource:v=>{currentSource=v;}};
}

test('wave miss creates a job and rereads with returned key and actual source', async()=>{
  const f=await fixture({source:'mix', fetches:[{pending:true,source:'mix'},{duration:12,step:.02,peaks:[],source:'vocals'}],
    job:Promise.resolve({id:'wave1',state:'queued'})});
  await f.waveform.load();
  assert.deepEqual(f.got.map(x=>x[0]), ['get','create','poll','get']);
  assert.deepEqual(f.got[3], ['get','u1','vocals','k1']);
  assert.equal(f.waveform.hasData(), true);
});

test('stale view leaves shared waveform job running and ignores its result', async()=>{
  let resolveJob;
  const job=new Promise(resolve=>{resolveJob=resolve;});
  let setUid;
  const f=await fixture({source:'mix', fetches:[{pending:true,source:'mix'}], job,
    afterJob:()=>setUid('u2')});
  setUid=f.setUid;
  const loading=f.waveform.load();
  await new Promise(resolve=>setImmediate(resolve));
  resolveJob({id:'shared',state:'queued'});
  await loading;
  assert.equal(f.got.some(x=>x[0]==='poll'), false);
  assert.equal(f.got.some(x=>x[0]==='cancel'), false);
  assert.equal(f.waveform.hasData(), false);
});

test('waveform click and step forward self-playing seeks through player.seekPlayback',async()=>{
  const f=await fixture({self:true,fetches:[{duration:12,step:.02,peaks:[],source:'mix'}]});
  await f.waveform.load();
  f.canvasEvents.click({button:0,clientX:250});
  f.seekButtons[0].onclick();
  assert.deepEqual(f.seeks,[5,12]);
});

test('waveform reloads when the audio source changes without a force flag',async()=>{
  const mix={duration:12,step:.02,peaks:[],source:'mix'};
  const vocals={duration:12,step:.02,peaks:[],source:'vocals'};
  const f=await fixture({source:'mix', fetches:[mix,vocals]});
  await f.waveform.load();
  assert.deepEqual(f.got.at(-1), ['get','u1','mix',undefined]);
  f.setSource('vocals');
  await f.waveform.load();
  assert.deepEqual(f.got.at(-1), ['get','u1','vocals',undefined]);
  assert.equal(f.waveform.hasData(), true);
});

test('waveform syncSource supersedes an in-flight mix load when source flips',async()=>{
  let resolveMix;
  const mixPromise=new Promise(resolve=>{resolveMix=resolve;});
  const vocals={duration:12,step:.02,peaks:[],source:'vocals'};
  const f=await fixture({source:'mix', fetches:[mixPromise,vocals]});
  const loading=f.waveform.load();
  await new Promise(resolve=>setImmediate(resolve));
  f.setSource('vocals');
  const syncing=f.waveform.syncSource();
  resolveMix({duration:12,step:.02,peaks:[],source:'mix'});
  await Promise.all([loading,syncing]);
  assert.equal(f.waveform.hasData(), true);
  assert.equal(f.got.filter(([kind])=>kind==='get').at(-1)[2], 'vocals');
});

test('clear invalidates a pending waveform result before leaving LRC',async()=>{
  let resolveMix;
  const mixPromise=new Promise(resolve=>{resolveMix=resolve;});
  const f=await fixture({source:'mix',fetches:[mixPromise]});
  const loading=f.waveform.load();
  await new Promise(resolve=>setImmediate(resolve));
  f.waveform.clear();
  resolveMix({duration:12,step:.02,peaks:[],source:'mix'});
  await loading;
  assert.equal(f.waveform.hasData(),false);
});

test('waveform entering LRC after source changed reloads matching source data',async()=>{
  const f=await fixture({source:'mix',fetches:[
    {duration:12,step:.02,peaks:[],source:'mix'},
    {duration:12,step:.02,peaks:[],source:'vocals'},
  ]});
  await f.waveform.load();
  f.waveform.clear();
  f.setSource('vocals');
  await f.waveform.syncSource();
  assert.equal(f.waveform.hasData(),true);
  assert.equal(f.got.at(-1)[2],'vocals');
});

test('waveform applyOffset updates offset, draws, ticks, highlight and saves',async()=>{
  const f=await fixture({self:true, fetches:[{duration:12,step:.02,peaks:[],source:'mix'}]});
  await f.waveform.load();
  const before=f.paints.length;
  await f.waveform.applyOffset(1.25);
  assert.equal(f.getOffset(), 1.25);
  assert.equal(f.elements.get('offval').textContent, '1.25s');
  assert.equal(f.syncs.length, 1);
  assert.ok(f.paints.length > before);
  assert.deepEqual(f.highlights, [5]);
  assert.deepEqual(f.saves, [['u1', 1.25]]);
});

test('waveform applyOffset does not highlight the viewed song with another song playback time',async()=>{
  const f=await fixture({self:false, fetches:[{duration:12,step:.02,peaks:[],source:'mix'}]});
  await f.waveform.load();
  await f.waveform.applyOffset(0.5);
  assert.deepEqual(f.highlights, []);
  assert.deepEqual(f.saves, [['u1', 0.5]]);
});
