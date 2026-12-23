const assert = require('node:assert/strict');
const test = require('node:test');
const vm = require('node:vm');
const {loadModule} = require('./helpers/frontend.cjs');

function deferred(){
  let resolve;
  const promise = new Promise(r=>{resolve=r;});
  return {promise,resolve};
}
async function tick(){ await new Promise(resolve=>setImmediate(resolve)); }

async function makeIntegrated({accompanimentDuration=20, firstSwitchGate=false, deferApplyTransform=false}={}){
  const context=vm.createContext({setTimeout,clearTimeout,performance});
  const {createPlaybackController}=await loadModule(context,'playback/controller.js');
  const {createPlayer}=await loadModule(context,'playback/player.js');
  const events=new Map();
  const emit=type=>{ for(const fn of events.get(type)||[]) fn(); };
  const firstGate=deferred();
  const applyGate=deferred();
  let accompanimentLoads=0;
  let transformCalls=0;
  const transforms=[], loops=[];
  const song={uid:'a',title:'A',artist:'',audio:'/audio/a'};
  const rows=[{t:2,text:'first'},{t:5,text:'second'},{t:40,text:'last'}];
  const audio={
    isNative:true,
    src:'',currentTime:0,duration:20,paused:true,ended:false,playbackRate:1,
    volume:1,muted:false,loop:false,loopStart:0,loopEnd:0,
    addEventListener(type,fn){(events.get(type)||events.set(type,[]).get(type)).push(fn);},
    removeEventListener(type,fn){events.set(type,(events.get(type)||[]).filter(x=>x!==fn));},
    preload:async function(){
      if(this.src.includes('source=accompaniment')){
        accompanimentLoads++;
        if(firstSwitchGate && accompanimentLoads===1) await firstGate.promise;
        this.duration=accompanimentDuration;
      }else this.duration=20;
    },
    seek:async function(value){ this.currentTime=value; emit('seeked'); return {}; },
    setTransform:async function(rate,key){
      transformCalls++;
      transforms.push([rate,key]);
      if(deferApplyTransform && transformCalls===2) await applyGate.promise;
      this.playbackRate=rate;
    },
    applyVolume:async function(volume,muted){this.volume=volume;this.muted=muted;return {};},
    setLoop:async function(start,end,from){this.loop=true;this.loopStart=start;this.loopEnd=end;loops.push([this.src,start,end,from]);return {};},
    clearLoop:async function(){this.loop=false;loops.push([this.src]);return {};},
    play:async function(){this.paused=false;emit('play');},
    pause:async function(){this.paused=true;emit('pause');},
  };
  let key=0;
  const controller=createPlaybackController({audio,getKey:()=>key});
  let viewed=song;
  const player=createPlayer({
    audio,controller,session:{begin(){},isCurrent:()=>true},viewedSong:()=>viewed,
    readerLines:()=>rows,editorRows:()=>rows,viewMode:()=>'normal',lyricOffset:()=>0,
    setCurrentLine(){},selectEditorRow(){},setWavePosition(){},view:{},
    songOrder:()=>['a'],findSong:()=>song,markLibraryPlaying(){},
    loadSong:async uid=>{viewed=String(uid)==='a'?song:{uid:String(uid)};return true;},
    api:async()=>({ok:true}),done(){},flash(){},reportClientError(){},now:()=>1000,
  });
  player.initPlaybackState();
  player.setAccompanimentPort({
    getState:()=>({cache:'ready',known:true,capability:{state:'available'},job:'none'}),
    refreshState:async()=>({cache:'ready',known:true,capability:{state:'available'},job:'none'}),
  });
  player.commitAudio();
  await tick();
  return {audio,controller,player,firstGate,applyGate,transforms,loops};
}

test('real controller and player preserve intent across a rapid second source switch',async()=>{
  const {audio,controller,player,firstGate}=await makeIntegrated({firstSwitchGate:true});
  audio.currentTime=15;
  const first=player.toggleAccompaniment();
  await Promise.resolve();
  await controller.seekSong(10);
  await controller.pause();
  const second=player.toggleAccompaniment();
  firstGate.resolve();
  const [firstResult,secondResult]=await Promise.all([first,second]);
  assert.equal(firstResult,false);
  assert.equal(secondResult,true);
  assert.equal(audio.src,'/audio/a');
  assert.equal(audio.currentTime,10);
  assert.equal(audio.paused,true);
  assert.equal(controller.isSourceTransitioning(),false);
});

test('real controller effective position clamps a shorter source before player rebuilds loop',async()=>{
  const {audio,controller,player,loops}=await makeIntegrated({accompanimentDuration:8});
  audio.currentTime=15;
  await player.toggleLineLoop();
  const switched=await player.toggleAccompaniment();
  assert.equal(switched,true);
  assert.equal(audio.src,'/audio/a?source=accompaniment');
  assert.equal(audio.currentTime,8);
  assert.equal(controller.playbackContext().time,8);
  assert.equal(controller.playbackContext().duration,8);
  assert.equal(loops.at(-1)[0],'/audio/a?source=accompaniment');
  assert.equal(loops.at(-1)[3],8);
});

test('real controller applyLatest reruns after intent revision changes mid-apply',async()=>{
  const {controller,player,applyGate,transforms}=await makeIntegrated({deferApplyTransform:true});
  const switching=player.toggleAccompaniment();
  await Promise.resolve();
  controller.recordUserIntent({rate:0.8,key:1});
  applyGate.resolve();
  assert.equal(await switching,true);
  assert.ok(transforms.some(([rate,key])=>rate===0.8 && key===1));
});
