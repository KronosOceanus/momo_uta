const assert = require('node:assert/strict');
const test = require('node:test');
const vm = require('node:vm');
const {loadModule} = require('./helpers/frontend.cjs');

function deferred(){
  let resolve,reject;
  const promise=new Promise((res,rej)=>{resolve=res;reject=rej;});
  return {promise,resolve,reject};
}

test('source switch restores state in order and clamps seek/loop to actual duration',async()=>{
  const {createSourceSwitcher}=await loadModule(vm.createContext({setTimeout,clearTimeout}),'playback/source-switch.js');
  const commands=[];
  const audio={src:'/audio/u',currentTime:18,duration:10,paused:false,ended:false,
    playbackRate:0.8,loop:true,loopStart:4,loopEnd:16,volume:0.35,muted:true,
    preload:async()=>{commands.push('load');},
    seek:async value=>{commands.push(['seek',value]);audio.currentTime=value;return {};},
    setTransform:async (...args)=>{commands.push(['transform',...args]);return {};},
    setLoop:async (...args)=>{commands.push(['loop',...args]);return {};},
    applyVolume:async (...args)=>{commands.push(['volume',...args]);return {};},
    play:async()=>{commands.push('play');audio.paused=false;},
  };
  const switcher=createSourceSwitcher({audio});
  const ok=await switcher.switchTo('/audio/u?source=accompaniment',{key:-2});
  assert.equal(ok,true);
  assert.deepEqual(commands,[
    'load',['seek',10],['transform',0.8,-2],['loop',4,10,10],['volume',0.35,true],'play',
  ]);
  assert.equal(audio.src,'/audio/u?source=accompaniment');
});

test('rapid source changes use the original capture and the newest target wins',async()=>{
  const {createSourceSwitcher}=await loadModule(vm.createContext({setTimeout,clearTimeout}),'playback/source-switch.js');
  const firstLoad=deferred(), loads=[];
  const audio={src:'/audio/u',currentTime:7,duration:30,paused:true,ended:false,
    playbackRate:1,loop:false,volume:1,muted:false,
    preload(){ const next=loads.shift(); return next ? next.promise : Promise.resolve(); },
    seek:async value=>{audio.currentTime=value;return {};},
    setTransform:async()=>({}), applyVolume:async()=>({}), play:async()=>{},
  };
  loads.push(firstLoad);
  const switcher=createSourceSwitcher({audio});
  const finishes=[];
  let current=true;
  const opening=switcher.switchTo('/audio/u?source=accompaniment',{isCurrent:()=>current,
    onFinish:(result,token)=>finishes.push([result.ok,token])});
  // Second click happens while the first load is still pending. It must retain
  // the original time, not the zero position exposed by the in-flight load.
  current=false;
  const closing=switcher.switchTo('/audio/u',{isCurrent:()=>true,
    onFinish:(result,token)=>finishes.push([result.ok,token])});
  firstLoad.resolve();
  assert.equal(await opening,false);
  assert.equal(await closing,true);
  assert.equal(audio.src,'/audio/u');
  assert.equal(audio.currentTime,7);
  assert.deepEqual(finishes,[[true,2]]);
});
