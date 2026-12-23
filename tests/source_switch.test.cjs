const assert = require('node:assert/strict');
const test = require('node:test');
const vm = require('node:vm');
const {loadModule} = require('./helpers/frontend.cjs');

function deferred(){
  let resolve, reject;
  const promise = new Promise((res, rej)=>{ resolve=res; reject=rej; });
  return {promise, resolve, reject};
}
async function flush(){ await new Promise(resolve=>setImmediate(resolve)); }

async function makeSwitcher(loaders=[]){
  const commands=[];
  const audio={src:'/audio/u',currentTime:7,duration:30,paused:false,ended:false,
    playbackRate:1,loop:false,loopStart:0,loopEnd:0,volume:1,muted:false,
    preload(){
      commands.push(['load',this.src]);
      const next=loaders.shift();
      return next ? next.promise : Promise.resolve();
    },
    seek:async value=>{commands.push(['seek',value]);audio.currentTime=value;return {};},
    setTransform:async(...args)=>{commands.push(['transform',...args]);return {};},
    setLoop:async(...args)=>{commands.push(['loop',...args]);return {};},
    applyVolume:async(...args)=>{commands.push(['volume',...args]);return {};},
    play:async()=>{commands.push(['play',audio.src]);audio.paused=false;},
    pause:async()=>{commands.push(['pause',audio.src]);audio.paused=true;},
  };
  const {createSourceSwitcher}=await loadModule(
    vm.createContext({setTimeout,clearTimeout}), 'playback/source-switch.js');
  return {audio,commands,switcher:createSourceSwitcher({audio})};
}

test('source switch returns confirmed final source and restores state in order',async()=>{
  const {audio,commands,switcher}=await makeSwitcher();
  const finishes=[];
  const result=await switcher.switchTo('/audio/u?source=accompaniment',{key:-2,
    onFinish:(value,token)=>finishes.push([value,token])});
  assert.equal(result.ok,true);
  assert.equal(result.stale,false);
  assert.equal(result.rolledBack,false);
  assert.equal(result.finalSource,'accompaniment');
  assert.equal(result.error,undefined);
  assert.equal(result.rollbackError,undefined);
  assert.deepEqual(commands,[
    ['load','/audio/u?source=accompaniment'],['seek',7],['transform',1,-2],
    ['volume',1,false],['play','/audio/u?source=accompaniment'],
  ]);
  assert.deepEqual(finishes,[[result,1]]);
  assert.equal(audio.src,'/audio/u?source=accompaniment');
});

test('source restore reports the actual clamped position and duration',async()=>{
  const {audio,switcher}=await makeSwitcher();
  audio.currentTime=29;
  audio.duration=8;
  let effective;
  const result=await switcher.switchTo('/audio/u?source=accompaniment',{
    onEffectivePosition:value=>{ effective=value; },
  });
  assert.equal(result.ok,true);
  assert.equal(effective.loaded,true);
  assert.equal(effective.position,8);
  assert.equal(effective.duration,8);
});

test('failed accompaniment load rolls back to mix and reports both result fields',async()=>{
  const failed=deferred(), recovered=deferred();
  const {audio,switcher}=await makeSwitcher([failed,recovered]);
  const opening=switcher.switchTo('/audio/u?source=accompaniment');
  failed.reject(new Error('accompaniment unavailable'));
  await Promise.resolve();
  recovered.resolve();
  const result=await opening;
  assert.equal(result.ok,false);
  assert.equal(result.stale,false);
  assert.equal(result.rolledBack,true);
  assert.equal(result.finalSource,'mix');
  assert.equal(result.error.message,'accompaniment unavailable');
  assert.equal(result.rollbackError,undefined);
  assert.equal(audio.src,'/audio/u');
});

test('failed mix switch rolls back to confirmed accompaniment',async()=>{
  const failed=deferred(), recovered=deferred();
  const {audio,switcher}=await makeSwitcher([failed,recovered]);
  audio.src='/audio/u?source=accompaniment';
  const closing=switcher.switchTo('/audio/u');
  failed.reject(new Error('mix unavailable'));
  await Promise.resolve();
  recovered.resolve();
  const result=await closing;
  assert.equal(result.ok,false);
  assert.equal(result.rolledBack,true);
  assert.equal(result.finalSource,'accompaniment');
  assert.equal(result.error.message,'mix unavailable');
  assert.equal(audio.src,'/audio/u?source=accompaniment');
});

test('both loads fail leave final source unknown',async()=>{
  const first=deferred(), second=deferred();
  const {audio,commands,switcher}=await makeSwitcher([first,second]);
  const opening=switcher.switchTo('/audio/u?source=accompaniment');
  first.reject(new Error('new source failed'));
  await Promise.resolve();
  second.reject(new Error('rollback failed'));
  const result=await opening;
  assert.equal(result.ok,false);
  assert.equal(result.rolledBack,false);
  assert.equal(result.finalSource,null);
  assert.equal(result.error.message,'new source failed');
  assert.equal(result.rollbackError.message,'rollback failed');
  assert.equal(result.pauseError,undefined);
  // src may have been written, but no load was confirmed.
  assert.equal(audio.src,'/audio/u');
  assert.deepEqual(audio.paused,true);
  assert.deepEqual(commands.map(([kind])=>kind),['load','load','pause']);
});

test('load succeeds but restore seek fails, then rollback succeeds',async()=>{
  const {audio,switcher}=await makeSwitcher();
  audio.seek=async()=>{
    if(audio.src.includes('source=accompaniment')) throw new Error('seek failed after load');
    return {};
  };
  const result=await switcher.switchTo('/audio/u?source=accompaniment');
  assert.equal(result.ok,false);
  assert.equal(result.rolledBack,true);
  assert.equal(result.finalSource,'mix');
  assert.equal(result.error.sourceLoaded,true);
  assert.equal(audio.src,'/audio/u');
});

test('confirmed target followed by failed rollback preload clears final source',async()=>{
  const target=deferred(), rollback=deferred();
  const {audio,commands,switcher}=await makeSwitcher([target,rollback]);
  audio.seek=async value=>{
    commands.push(['seek',value]);
    if(audio.src.includes('source=accompaniment')) throw new Error('target seek failed');
    return {};
  };
  const opening=switcher.switchTo('/audio/u?source=accompaniment');
  target.resolve();
  for(let i=0;i<6 && commands.length<3;i++) await flush();
  assert.equal(audio.src,'/audio/u');
  rollback.reject(new Error('rollback preload failed'));
  const result=await opening;
  assert.equal(result.ok,false);
  assert.equal(result.rolledBack,false);
  assert.equal(result.finalSource,null);
  assert.equal(result.error.message,'target seek failed');
  assert.equal(result.rollbackError.message,'rollback preload failed');
  assert.equal(audio.src,'/audio/u');
  assert.equal(audio.paused,true);
  assert.deepEqual(commands.map(([kind])=>kind),['load','seek','load','pause']);
});

test('rollback waiting for preload is superseded by a newer switch',async()=>{
  const target=deferred(), rollback=deferred(), newest=deferred();
  const {audio,commands,switcher}=await makeSwitcher([target,rollback,newest]);
  const old=switcher.switchTo('/audio/u?source=accompaniment');
  target.reject(new Error('target failed'));
  for(let i=0; i<5 && commands.length<2; i++) await flush();
  assert.equal(audio.src,'/audio/u');
  const latest=switcher.switchTo('/audio/u?source=accompaniment');
  newest.resolve();
  const latestResult=await latest;
  assert.equal(latestResult.ok,true);
  assert.equal(latestResult.finalSource,'accompaniment');
  rollback.resolve();
  const oldResult=await old;
  assert.equal(oldResult.stale,true);
  assert.equal(oldResult.finalSource,null);
  assert.deepEqual(commands.map(([kind])=>kind),['load','load','load','seek','transform','volume','play']);
  assert.equal(audio.src,'/audio/u?source=accompaniment');
});

test('invalidate releases the old transaction and prevents post-load operations',async()=>{
  const loading=deferred();
  const {audio,commands,switcher}=await makeSwitcher([loading]);
  const finishes=[];
  const pending=switcher.switchTo('/audio/u?source=accompaniment',{
    onFinish:(result,token)=>finishes.push([result,token])});
  switcher.invalidate();
  assert.equal(finishes.length,1);
  assert.equal(finishes[0][0].stale,true);
  loading.resolve();
  const result=await pending;
  assert.equal(result.stale,true);
  // The delayed preload microtask sees the invalidated token before calling
  // audio.preload, so no load side effect starts after invalidate.
  assert.deepEqual(commands.map(([kind])=>kind),[]);
  assert.equal(audio.currentTime,7);
});

test('isCurrent invalidation without a newer switch releases its own freeze',async()=>{
  const loading=deferred();
  const {audio,commands,switcher}=await makeSwitcher([loading]);
  const finishes=[];
  let valid=true;
  const pending=switcher.switchTo('/audio/u?source=accompaniment',{
    isCurrent:()=>valid,
    onFinish:(result,token)=>finishes.push([result,token]),
  });
  valid=false;
  loading.resolve();
  const result=await pending;
  assert.equal(result.stale,true);
  assert.equal(finishes.length,1);
  assert.equal(finishes[0][0].stale,true);
  assert.deepEqual(commands.map(([kind])=>kind),[]);
  assert.equal(audio.currentTime,7);
});

test('rapid source changes share the original snapshot and only latest transaction finishes',async()=>{
  const first=deferred();
  const {audio,commands,switcher}=await makeSwitcher([first]);
  const finishes=[];
  const opening=switcher.switchTo('/audio/u?source=accompaniment',{
    onFinish:(result,token)=>finishes.push([result,token])});
  const closing=switcher.switchTo('/audio/u',{
    onFinish:(result,token)=>finishes.push([result,token])});
  first.resolve();
  const oldResult=await opening;
  const newResult=await closing;
  assert.equal(oldResult.stale,true);
  assert.equal(newResult.ok,true);
  assert.equal(newResult.finalSource,'mix');
  assert.deepEqual(finishes.map(([,token])=>token),[2]);
  assert.equal(audio.currentTime,7);
  assert.deepEqual(commands.filter(([kind])=>kind==='seek'),[['seek',7]]);
});
