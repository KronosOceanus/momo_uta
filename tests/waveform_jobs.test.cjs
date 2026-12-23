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
  let uid='u1', generation=0;
  const view = {songUid:()=>uid, songDuration:()=>12, offset:()=>0, activeRowTime:()=>0,
    rowTimes:()=>[], navItems:()=>[], selectRow:noop, waveSource:()=>source};
  const requests = {begin:()=>++generation, isCurrent:seq=>seq===generation};
  const got=[];
  const seeks=[];
  const waveform = module.createWaveform({dom, view, playback:{isSelfPlaying:()=>self,
      currentSongTime:()=>5,duration:()=>12,seekPlayback:time=>seeks.push(time)}, offset:{canEdit:()=>false},
    requests, settings:{timeout_s:1, poll_ms:1},
    fetchWave:async (id, src, key)=>{got.push(['get',id,src,key]); return fetches.shift();},
    createWaveJob:async (id, src)=>{got.push(['create',id,src]); const result=await job; afterJob?.(); return result;},
    getWaveJob:async id=>{got.push(['poll',id]); return {id,state:'done',result:{uid:'u1',key:'k1',source:'vocals'}};},
    ui:{fmt:x=>String(x), themeColor:()=>'', inlineEdit:noop, paintTicks:noop, done:noop},
  });
  waveform.init();
  return {waveform, got, elements, canvasEvents, seekButtons, seeks, setUid:v=>{uid=v;}};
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
