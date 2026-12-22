const assert = require('node:assert/strict');
const test = require('node:test');
const vm = require('node:vm');
const {loadModule} = require('./helpers/frontend.cjs');

async function fixture({result, refreshed, current='u1', mode='normal', duringWait, autoStart=true}={}) {
  const classes=new Set();
  const chip={hidden:true,textContent:'',classList:{
    toggle(name, force){ const on=force===undefined? !classes.has(name):!!force; if(on) classes.add(name); else classes.delete(name); },
    remove(...names){ for(const name of names) classes.delete(name); },
    contains(name){ return classes.has(name); },
  }};
  const context=vm.createContext({document:{getElementById:id=>id==='vchip'?chip:null}, setTimeout, clearTimeout});
  const module=await loadModule(context,'vocals.js');
  const calls=[];
  const song={uid:'u1',title:'Song',vocals:{state:'none'}};
  const service=module.createVocals({autoStart, viewedSong:()=>current==='u1'?song:{uid:current},
    librarySongTitle:()=>'', viewMode:()=>mode,
    api:async(path,body)=>{
      calls.push([path,body]);
      if(path==='/api/jobs') return {id:'v1',state:'queued'};
      if(path==='/api/song/u1') return refreshed;
      throw new Error('unexpected request '+path);
    },
    waitJob:async(id,onState)=>{
      await duringWait?.();
      const job={id,state:'done',result};
      onState(job);
      return job;
    },
    refreshSong:uid=>{calls.push(['refreshSong',uid]);return Promise.resolve(refreshed);},
    loadWave:force=>calls.push(['loadWave',force]), done:()=>{},
  });
  return {service, chip, calls, setCurrent:value=>{current=value;}};
}

test('vocal completion rereads committed song state and refreshes the visible badge',async()=>{
  const refreshed={uid:'u1',vocals:{state:'done',has_vocals:true}};
  const f=await fixture({result:refreshed.vocals,refreshed});
  await f.service.startVocals('u1');
  assert.equal(f.chip.textContent,'有人声');
  assert.equal(f.chip.hidden,false);
  assert.equal(f.service.vocals.hasAudio('u1'),true);
  assert.ok(f.calls.some(([path])=>path==='refreshSong'));
});

test('vocal completion keeps the committed no-vocals result',async()=>{
  const refreshed={uid:'u1',vocals:{state:'done',has_vocals:false}};
  const f=await fixture({result:refreshed.vocals,refreshed});
  await f.service.startVocals('u1');
  assert.equal(f.chip.textContent,'纯音乐');
  assert.equal(f.service.vocals.hasAudio('u1'),false);
});

test('completion for a song no longer viewed does not overwrite the visible song',async()=>{
  const refreshed={uid:'u1',vocals:{state:'done',has_vocals:true}};
  const f=await fixture({result:refreshed.vocals,refreshed,
    duringWait:async()=>{f.setCurrent('u2');f.service.vocals.showSong({uid:'u2',vocals:{state:'none'}});}});
  await f.service.startVocals('u1');
  assert.equal(f.chip.hidden,true);
  assert.equal(f.service.vocals.hasAudio('u1'),true);
});

test('viewing B keeps A cache status addressable by A UID',async()=>{
  const f=await fixture({});
  f.service.vocals.showSong({uid:'A',vocals:{state:'done',has_vocals:true}});
  f.setCurrent('B');
  f.service.vocals.showSong({uid:'B',vocals:{state:'none'}});
  assert.equal(f.service.accompanimentState('A').cache,'ready');
  assert.equal(f.service.accompanimentState('B').cache,'none');
});

test('unknown playing-song status is refreshed by its UID before separation',async()=>{
  const refreshed={uid:'u1',vocals:{state:'done',has_vocals:true}};
  const f=await fixture({refreshed});
  const info=await f.service.refreshAccompanimentState('u1');
  assert.equal(info.cache,'ready');
  assert.equal(info.known,true);
  assert.ok(f.calls.some(([path,value])=>path==='refreshSong'&&value==='u1'));
});

test('an explicit accompaniment request bypasses auto_start=false and reports completion',async()=>{
  const refreshed={uid:'u1',vocals:{state:'done',has_vocals:true}};
  const f=await fixture({autoStart:false,result:refreshed.vocals,refreshed});
  assert.equal(f.calls.some(([path])=>path==='/api/jobs'),false);
  let outcome=null;
  const request=f.service.requestAccompaniment('u1',value=>{outcome=value;});
  assert.equal(request.state,'queued');
  await new Promise(resolve=>setTimeout(resolve,0));
  assert.equal(f.calls.filter(([path])=>path==='/api/jobs').length,1);
  assert.equal(outcome.state,'done');
  assert.equal(outcome.jobId,'v1');
  assert.equal(outcome.result.has_vocals,true);
});

test('an accompaniment click subscribes to an already running LRC task without starting another',async()=>{
  const refreshed={uid:'u1',vocals:{state:'done',has_vocals:true}};
  let entered;
  const started=new Promise(resolve=>{entered=resolve;});
  let release;
  const gate=new Promise(resolve=>{release=resolve;});
  const f=await fixture({result:refreshed.vocals,refreshed,
    duringWait:async()=>{entered();await gate;}});
  const lrcTask=f.service.startVocals('u1');
  await started;
  let outcome=null;
  f.service.requestAccompaniment('u1',value=>{outcome=value;});
  release();
  await lrcTask;
  await new Promise(resolve=>setTimeout(resolve,0));
  assert.equal(f.calls.filter(([path])=>path==='/api/jobs').length,1);
  assert.equal(outcome.state,'done');
  assert.equal(outcome.jobId,'v1');
});
