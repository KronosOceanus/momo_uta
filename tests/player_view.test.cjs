const assert = require('node:assert/strict');
const vm = require('node:vm');
const test = require('node:test');
const {loadModule} = require('./helpers/frontend.cjs');

async function makePlayer(withView = false) {
  const context = vm.createContext({setTimeout,clearTimeout}); // The owner has no browser DOM globals.
  const {createPlayer} = await loadModule(context, 'playback/player.js');
  const song = {uid:'a', title:'Song A', artist:'Artist'};
  let viewed = song;
  let mode = 'normal';
  let line = -1;
  const rows = [{t:-1, text:'first'}, {t:2, text:'作詞：credit'}, {t:5, text:'verse'}, {t:40, text:'last'}];
  const transforms = [], seeks = [], modeSaves = [], loopCommands = [], messages = [], logs = [];
  const audio = {isNative:true, paused:true, volume:0, preload:async () => {}};
  const controller = {
    duration: () => 20, snapshot: () => ({songTime:audio.currentTime??5, duration:20}), currentSongTime: () => audio.currentTime??5,
    setTransform: async (...args) => { transforms.push(args); },
    seekSong: async time => { seeks.push(time); return true; },
    setLoop: async (...args) => { loopCommands.push([audio.src, ...args]); },
    clearLoop: async () => { loopCommands.push([audio.src]); },
  };
  const dom = withView ? await makeView(context) : {};
  const player = createPlayer({
    audio, controller, session:{begin() {}}, viewedSong:() => viewed,
    viewMode:() => mode, readerLines:() => rows, editorRows:() => rows,
    lyricOffset:() => 0, setCurrentLine:i => { line=i; }, view:dom.view,
    songOrder:() => ['a','b'], findSong:() => song, markLibraryPlaying() {},
    api:async (path, body) => { modeSaves.push([path, body.mode]); return {ok:true}; },
    flash: message => messages.push(message), done: message => messages.push(message),
    reportClientError: (...args) => logs.push(args),
  });
  player.initPlaybackState();
  return {
    ...dom, player, audio, controller, transforms, seeks, modeSaves, loopCommands, messages, logs, current:() => line,
    browseOther() { viewed={uid:'b'}; }, enterEditor() { mode='lrc'; },
  };
}

async function makeView(context) {
  const {createPlayerView} = await loadModule(context, 'playback/player-view.js');
  function element() {
    const classes = new Set();
    const children = [];
    return {
      children, style:{}, scrolls:[], offsetHeight:20, clientHeight:100, scrollHeight:200,
      get offsetTop() { return this.parent?.children.indexOf(this)*20; },
      set innerHTML(html) { this.html=html; children.length=0; },
      get innerHTML() { return this.html; },
      classList:{add:name => classes.add(name), contains:name => classes.has(name),
        toggle(name, on) { if(on) classes.add(name); else classes.delete(name); }},
      appendChild(child) {
        if(child.fragment) { child.children.forEach(node => this.appendChild(node)); return; }
        child.parent=this; children.push(child);
      },
      remove() { const siblings=this.parent.children; siblings.splice(siblings.indexOf(this), 1); },
      scrollIntoView(opts) { this.scrolls.push(opts.block); },
    };
  }
  const ids = ['songloop','loop','prev','next','play2','back10','fwd10','seek','backplaying','ttl','accompaniment',
    'tcur','tdur','fill','thumb','play2ico','mute','ticks','rate','rv','speedpick','keypick'];
  const elements = new Map(ids.map(id => [id, element()]));
  const el = id => elements.get(id);
  el('seek').getBoundingClientRect = () => ({left:20, width:200});
  for(const id of ['speedpick','keypick'])
    el(id).getBoundingClientRect = () => ({left:260, width:80, top:90, bottom:110});
  const readers = [element(), element(), element()];
  const editors = readers.map((_, i) => ({...element(), dataset:{i:String(i)}}));
  const side = [];
  let selected = false;
  const body = element();
  const view = createPlayerView({
    document: {
      body, getElementById:el, createElement:element, createDocumentFragment:() => ({...element(), fragment:true}),
      querySelectorAll:selector => selector==='.ln' ? readers : editors,
      querySelector:selector => editors.find(row => selector===`.lerow[data-i="${row.dataset.i}"]`),
    },
    viewport:() => ({width:300,height:200}), editorHasSelection:() => selected,
    paintReaderLine:i => side.push(i),
  });
  return {el, view, readers, editors, body, side, selectEditor() { selected=true; }};
}

test('player owns source, transform and lyric state without a DOM or view adapter', async () => {
  const {player, audio, transforms, current} = await makePlayer();
  player.bindPlayMode();
  player.commitAudio();
  assert.equal(player.playingUid(), 'a');
  assert.equal(audio.src, '/audio/a');
  player.setPlayMode('one');
  assert.equal(player.playMode(), 'one');
  await player.applySpeed(0.8);
  await player.applyKey(-2);
  assert.deepEqual(transforms, [[0.8, 0], [0.8, -2]]);
  assert.equal(player.rate(), 0.8);
  assert.equal(player.key(), -2);
  player.highlight(2);
  assert.equal(current(), 2);
});

function state(cache, capability='available', known=true){
  return {cache,known,job:'none',capability:{state:capability}};
}

test('accompaniment button switches sources transactionally and resets on song change',async()=>{
  const {player,audio,el,browseOther}=await makePlayer(true);
  const commands=[];
  Object.assign(audio,{currentTime:6,duration:20,paused:false,ended:false,playbackRate:0.9,volume:0.4,
    loop:true,loopStart:4,loopEnd:13,muted:true,
    preload:async()=>{commands.push('load');},
    seek:async value=>{commands.push(['seek',value]);audio.currentTime=value;return {};},
    setTransform:async(...args)=>{commands.push(['transform',...args]);return {};},
    setLoop:async(...args)=>{commands.push(['loop',...args]);return {};},
    applyVolume:async(...args)=>{commands.push(['volume',...args]);return {};},
    play:async()=>{commands.push('play');audio.paused=false;},
  });
  player.setAccompanimentPort({getState:()=>state('ready')});
  player.commitAudio();
  assert.equal(el('accompaniment').disabled,false);
  assert.equal(await player.toggleAccompaniment(),true);
  assert.equal(audio.src,'/audio/a?source=accompaniment');
  assert.deepEqual(commands.slice(-6),[
    'load',['seek',6],['transform',0.9,0],['loop',4,13,6],['volume',0.4,true],'play',
  ]);
  browseOther();
  player.commitAudio();
  assert.equal(audio.src,'/audio/b');
  assert.equal(player.playingItem().uid,'b');
  assert.equal(el('accompaniment').textContent,'伴奏：关');
});

test('viewing another song does not change the playing UID used for cache preflight',async()=>{
  const {player,audio,browseOther}=await makePlayer(true);
  player.commitAudio();
  browseOther();
  let requested=0;
  player.setAccompanimentPort({
    getState:()=>state('none','unknown',false),
    refreshState:async uid=>{assert.equal(uid,'a');return state('ready','unknown');},
    request:()=>{requested++;return {state:'queued'};},
  });
  assert.equal(await player.toggleAccompaniment(),true);
  assert.equal(audio.src,'/audio/a?source=accompaniment');
  assert.equal(requested,0);
});

test('unknown capability permits a task; pure and explicit unavailability do not',async()=>{
  const {player,el,audio}=await makePlayer(true);
  const button=el('accompaniment'), requests=[];
  let info=state('none','unknown');
  player.setAccompanimentPort({getState:()=>info,
    request(uid,callback){requests.push({uid,callback});return {state:'queued'};}});
  assert.equal(button.disabled,true);
  player.commitAudio();
  assert.equal(button.disabled,false);
  assert.equal(player.toggleAccompaniment(),true);
  assert.equal(requests[0].uid,'a');
  player.toggleAccompaniment();
  requests[0].callback({state:'done',result:{has_vocals:true}});
  assert.equal(audio.src,'/audio/a');
  for(info of [state('pure','unknown'),state('none','unavailable')]){
    player.syncAccompaniment();
    assert.equal(button.disabled,true);
    assert.equal(player.toggleAccompaniment(),false);
    assert.equal(button.textContent,'伴奏：不可用');
  }
  assert.equal(requests.length,1);
});

test('failed cache preflight does not toast and permits retry',async()=>{
  const {player,el,audio,messages}=await makePlayer(true);
  player.commitAudio();
  let tries=0;
  player.setAccompanimentPort({getState:()=>state('none','unknown',false),refreshState:async()=>{
    if(++tries===1) throw new Error('offline');
    return state('ready','unknown');
  }});
  assert.equal(await player.toggleAccompaniment(),false);
  assert.equal(el('accompaniment').textContent,'伴奏：关');
  assert.equal(messages.length,0);
  assert.equal(await player.toggleAccompaniment(),true);
  assert.equal(audio.src,'/audio/a?source=accompaniment');
});

test('successful separation completion automatically switches to accompaniment',async()=>{
  const {player,audio,el}=await makePlayer(true);
  player.commitAudio();
  let terminal;
  player.setAccompanimentPort({getState:()=>state('none'),request:(uid,onTerminal)=>{
    assert.equal(uid,'a');
    terminal=onTerminal;
    return {state:'queued',jobId:'job-1'};
  }});
  assert.equal(player.toggleAccompaniment(),true);
  terminal({state:'done',jobId:'job-1',result:{has_vocals:true}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(audio.src,'/audio/a?source=accompaniment');
  assert.equal(el('accompaniment').textContent,'伴奏：开');
});

test('background pure completion clears pending accompaniment intent and disables the button',async()=>{
  const {player,el}=await makePlayer(true);
  let info=state('none','unknown',true);
  player.setAccompanimentPort({getState:()=>info,
    request:()=>({state:'queued',jobId:'job-1'})});
  player.commitAudio();
  assert.equal(player.toggleAccompaniment(),true);
  assert.equal(el('accompaniment').textContent,'伴奏：开');
  info=state('pure','available',true);
  player.onAccompanimentStateChanged('b'); // another UID must not affect A
  assert.equal(el('accompaniment').textContent,'伴奏：开');
  player.onAccompanimentStateChanged('a');
  assert.equal(el('accompaniment').textContent,'伴奏：不可用');
  assert.equal(el('accompaniment').disabled,true);
  assert.equal(player.toggleAccompaniment(),false);
});

test('same-song reload invalidates an in-flight switch and reapplies intent, transforms and loop',async()=>{
  const {player,audio,transforms,loopCommands}=await makePlayer(true);
  player.setAccompanimentPort({getState:()=>state('ready')});
  player.commitAudio();
  await player.applySpeed(0.8);
  await player.applyKey(-2);
  await player.toggleLineLoop();
  transforms.length=0;
  loopCommands.length=0;
  let release;
  const pending=new Promise(resolve=>{release=resolve;});
  let loads=0;
  audio.preload=()=>loads++===0?pending:Promise.resolve();
  const switching=player.toggleAccompaniment();
  player.loadSource(player.playingItem());
  assert.equal(audio.src,'/audio/a?source=accompaniment');
  release();
  assert.equal(await switching,false);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(audio.src,'/audio/a?source=accompaniment');
  assert.equal(player.rate(),0.8);
  assert.equal(player.key(),-2);
  assert.equal(player.loopEnabled(),true);
  assert.deepEqual(transforms,[[0.8,-2]]);
  assert.deepEqual(loopCommands,[['/audio/a?source=accompaniment',5,40,5]]);
});

for(const action of ['close','change song']){
  test(`stale cache preflight after ${action} cannot start a task or switch source`,async()=>{
    const {player,audio,browseOther,messages}=await makePlayer(true);
    player.commitAudio();
    let finish;
    player.setAccompanimentPort({getState:()=>state('none','unknown',false),
      refreshState:()=>new Promise(resolve=>{finish=resolve;}),
      request:()=>assert.fail('stale task')});
    const pending=player.toggleAccompaniment();
    if(action==='close') player.toggleAccompaniment();
    else {browseOther();player.commitAudio();}
    finish(state(action==='close'?'none':'ready'));
    assert.equal(await pending,false);
    assert.equal(audio.src,action==='close'?'/audio/a':'/audio/b');
    assert.equal(messages.length,0);
  });
}

for(const initial of ['mix','accompaniment']){
  test(`failed switch restores ${initial} exactly once and reports one error`,async()=>{
    const {player,audio,el,logs,messages}=await makePlayer(true);
    player.setAccompanimentPort({getState:()=>state('ready')});
    player.commitAudio();
    if(initial==='accompaniment') await player.toggleAccompaniment();
    const original=audio.src,loads=[];
    audio.preload=async()=>{loads.push(audio.src);if(audio.src!==original) throw new Error('load failed');};
    assert.equal(await player.toggleAccompaniment(),false);
    assert.equal(audio.src,original);
    assert.equal(loads.length,2);
    assert.equal(el('accompaniment').textContent,initial==='mix'?'伴奏：关':'伴奏：开');
    assert.equal(logs[0][0],'accompaniment_switch');
    assert.equal(logs[0][3].finalSource,initial);
    assert.equal(messages.length,1);
    assert.match(messages[0],initial==='mix'?/已恢复原曲/:/已恢复伴奏/);
  });
}

test('a failed state restore keeps the confirmed final source reflected by the button',async()=>{
  const {player,audio,el,logs,messages}=await makePlayer(true);
  player.setAccompanimentPort({getState:()=>state('ready')});
  player.commitAudio();
  audio.setTransform=async()=>{throw new Error('transform failed');};
  assert.equal(await player.toggleAccompaniment(),false);
  assert.equal(audio.src,'/audio/a');
  assert.equal(el('accompaniment').textContent,'伴奏：关');
  assert.equal(logs[0][3].finalSource,'mix');
  assert.equal(logs[0][3].rollbackError,'transform failed');
  assert.equal(messages.length,1);
  assert.match(messages[0],/最终音源已确认：原曲/);
});

test('unconfirmed rollback stops playback, reports both failures and permits reloading',async()=>{
  const {player,audio,el,logs,messages}=await makePlayer(true);
  const refreshed=[];
  player.setAccompanimentPort({getState:()=>state('ready'),
    refreshState:(uid,opts)=>{refreshed.push([uid,opts]);return Promise.resolve();}});
  player.commitAudio();
  await player.toggleAccompaniment();
  let loads=0,pauses=0;
  audio.preload=async()=>{throw new Error(`fail ${++loads}`);};
  audio.pause=()=>{pauses++;};
  assert.equal(await player.toggleAccompaniment(),false);
  assert.equal(pauses,1);
  assert.equal(loads,2);
  assert.equal(audio.src,'');
  assert.equal(el('accompaniment').textContent,'伴奏：关');
  assert.equal(logs[0][3].finalSource,null);
  assert.equal(logs[0][3].rollbackError,'fail 2');
  assert.equal(messages.length,1);
  assert.match(messages[0],/音源未知且已暂停/);
  assert.equal(refreshed.length,1);
  assert.equal(refreshed[0][0],'a');
  assert.equal(refreshed[0][1].force,true);
  audio.preload=async()=>{};
  player.commitAudio();
  assert.equal(audio.src,'/audio/a');
});

test('pause failure is reported as not paused instead of claiming a safe stop',async()=>{
  const {player,audio,messages}=await makePlayer(true);
  player.setAccompanimentPort({getState:()=>state('ready')});
  player.commitAudio();
  await player.toggleAccompaniment();
  audio.preload=async()=>{throw new Error('rollback load failed');};
  audio.pause=async()=>{throw new Error('pause failed');};
  assert.equal(await player.toggleAccompaniment(),false);
  assert.match(messages[0],/音源未知且未能暂停，请手动停止后重新播放/);
});

test('failed rollback preload after target load clears source and turns accompaniment off',async()=>{
  const {player,audio,el,logs,messages}=await makePlayer(true);
  player.setAccompanimentPort({getState:()=>state('ready')});
  player.commitAudio();
  audio.seek=async()=>{
    if(audio.src.includes('source=accompaniment')) throw new Error('target seek failed');
    return {};
  };
  audio.preload=async()=>{
    if(audio.src==='/audio/a') throw new Error('rollback preload failed');
  };
  let pauses=0;
  audio.pause=()=>{pauses++;audio.paused=true;};
  assert.equal(await player.toggleAccompaniment(),false);
  assert.equal(pauses,1);
  assert.equal(audio.src,'');
  assert.equal(el('accompaniment').textContent,'伴奏：关');
  assert.equal(logs[0][3].finalSource,null);
  assert.equal(logs[0][3].rollbackError,'rollback preload failed');
  assert.equal(messages.length,1);
  assert.match(messages[0],/音源未知且已暂停，请重新播放/);
});

test('canceling vocals retries once; a later failure returns the button to off',async()=>{
  const {player,audio,el,messages}=await makePlayer(true);
  player.commitAudio();
  const requests=[];
  player.setAccompanimentPort({
    getState:()=>state('none'),
    request:(uid,onTerminal)=>{
      requests.push({uid,onTerminal});
      return {state:requests.length===1?'canceling':'queued',jobId:'job-'+requests.length};
    },
  });
  assert.equal(player.toggleAccompaniment(),true);
  assert.equal(player.playingItem().uid,'a');
  assert.equal(messages.at(-1),'人声分离正在取消，完成后自动重新开始');
  requests[0].onTerminal({state:'canceled',jobId:'job-1',retryable:true,userCanceled:false});
  assert.equal(requests.length,2);
  assert.equal(el('accompaniment').textContent,'伴奏：开');
  requests[1].onTerminal({state:'failed',jobId:'job-2',retryable:false,userCanceled:false});
  assert.equal(el('accompaniment').textContent,'伴奏：关');
  assert.equal(audio.src,'/audio/a');
});

for (const outcome of ['already applied', 'late success', 'late rejection']) {
  test(`switching songs resets transform and loop with ${outcome}`, async () => {
    const {player, audio, controller, el, browseOther, loopCommands, messages} = await makePlayer(true);
    const transformCommands = [];
    let respondToOldRequest;
    controller.setTransform = async (rate, key) => {
      transformCommands.push([audio.src, rate, key]);
      if (rate === 0.8 && audio.src === '/audio/a') {
        await new Promise((resolve, reject) => { respondToOldRequest = {resolve, reject}; });
      }
    };

    player.commitAudio();
    await player.applyKey(3);
    await player.applySpeed(1.2);
    await player.toggleLineLoop();
    assert.deepEqual([player.key(), player.rate(), player.loopEnabled()], [3, 1.2, true]);

    let oldRequest;
    if (outcome !== 'already applied') {
      oldRequest = player.applySpeed(0.8);
      await player.applySpeed(0.9); // Queued for A while its first transform is in flight.
      assert.equal(el('rate').disabled, true);
    }

    const messageCount = messages.length;
    browseOther();
    player.commitAudio();
    assert.equal(audio.src, '/audio/b');
    assert.deepEqual([player.key(), player.rate(), player.loopEnabled()], [0, 1, false]);
    assert.equal(el('loop').textContent, '单句循环：关');
    const disabledOnSwitch = el('rate').disabled;

    if (oldRequest) {
      if (outcome === 'late success') respondToOldRequest.resolve(null);
      else respondToOldRequest.reject(new Error('原生音频请求已取消'));
      await oldRequest;
    }

    await player.toggleLineLoop();
    assert.deepEqual([player.key(), player.rate(), player.loopEnabled()], [0, 1, true]);
    assert.equal(el('loop').textContent, '单句循环：开');
    assert.equal(el('speedpick').textContent, '1.0×');
    assert.equal(el('keypick').textContent, '原调');
    assert.equal(disabledOnSwitch, false);
    for (const control of ['rate', 'speedpick', 'keypick']) {
      assert.equal(el(control).disabled, false);
    }
    assert.equal(messages.length, messageCount);
    assert.deepEqual(transformCommands.filter(([src]) => src === '/audio/b'), []);
    assert.deepEqual(loopCommands, [['/audio/a', 5, 40, 5], ['/audio/a'], ['/audio/b', 5, 40, 5]]);

    await player.applyKey(-2);
    assert.deepEqual(transformCommands.at(-1), ['/audio/b', 1, -2]);
  });
}

test('player view paints transport and ticks and converts pointer position without owning a seek', async () => {
  const {player, el, browseOther, seeks} = await makePlayer(true);
  player.commitAudio();
  assert.equal(el('ttl').textContent, '▶ Song A · Artist');
  assert.equal(el('prev').disabled, false);
  assert.equal(el('backplaying').hidden, true);
  assert.deepEqual(el('ticks').children.map(tick => tick.style.left), ['0%', '25%', '100%']);

  player.paintTransport();
  assert.equal(el('tcur').textContent, '0:05');
  assert.equal(el('tdur').textContent, '0:20');
  assert.equal(el('fill').style.width, '25%');
  assert.equal(el('thumb').style.left, '25%');
  assert.equal(el('play2ico').textContent, '▶');
  assert.equal(el('mute').textContent, '🔇');

  browseOther();
  player.paintTicks();
  player.syncBackPlaying();
  assert.equal(el('ticks').children.length, 0);
  assert.equal(el('backplaying').hidden, false);
  player.seekToClientX(70);
  player.seekToClientX(400);
  assert.deepEqual(seeks, [5,20]);
});

test('player view highlights reader and editor lines with their own scroll rules', async () => {
  const {player, audio, readers, editors, side, enterEditor, selectEditor, current} = await makePlayer(true);
  player.highlight(2);
  assert.equal(current(), 2);
  assert.equal(readers[2].classList.contains('on'), true);
  assert.deepEqual(readers[2].scrolls, ['center']);
  player.highlight(1); // Metadata clears the reader highlight without scrolling.
  assert.equal(readers.some(row => row.classList.contains('on')), false);
  assert.deepEqual(readers[1].scrolls, []);
  assert.deepEqual(side, [2,1]);

  enterEditor();
  player.highlight(0);
  assert.equal(editors[0].classList.contains('cur'), true);
  assert.deepEqual(editors[0].scrolls, ['nearest']);
  audio.paused=false;
  player.highlight(2);
  assert.equal(editors[0].classList.contains('cur'), false);
  assert.equal(editors[2].classList.contains('cur'), true);
  assert.deepEqual(editors[2].scrolls, []);
  audio.paused=true;
  selectEditor();
  player.highlight(1);
  assert.deepEqual(editors[1].scrolls, []);
  assert.deepEqual(side, [2,1]);
});

test('play mode and value menu controls invoke the existing player commands', async () => {
  const {player, el, body, transforms, modeSaves} = await makePlayer(true);
  player.bindPlayMode();
  assert.match(el('songloop').innerHTML, /列表循环/);
  el('songloop').onclick();
  assert.equal(player.playMode(), 'one');
  assert.deepEqual(modeSaves, [['/api/play_mode','one']]);
  assert.match(el('songloop').innerHTML, /单曲循环/);

  player.setSpeedUI(1, false);
  player.openSpeedPicker();
  assert.equal(body.children.length, 0); // No speed target yet.
  player.commitAudio();
  player.openSpeedPicker();
  const [speedMenu] = body.children;
  assert.equal(speedMenu.className, 'valmenu');
  assert.equal(speedMenu.style.left, '212px');
  assert.equal(speedMenu.style.top, '64px');
  assert.equal(speedMenu.children.find(b => b.classList.contains('on')).textContent, '1.0×');

  player.openKeyPicker(); // Opening another picker removes the speed menu.
  assert.equal(body.children.length, 1);
  const [keyMenu] = body.children;
  assert.notEqual(keyMenu, speedMenu);
  assert.equal(keyMenu.children.find(b => b.classList.contains('on')).textContent, '原调');
  el('rate').value='0.8'; // An updated range value must be used when changing pitch.
  let stopped = false;
  keyMenu.children.find(b => b.textContent==='-2').onclick({stopPropagation() { stopped=true; }});
  assert.equal(stopped, true);
  assert.equal(body.children.length, 0);
  assert.equal(el('rate').disabled, true);
  assert.deepEqual(transforms, [[0.8,-2]]);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(player.key(), -2);
  assert.equal(el('keypick').textContent, '-2');
  assert.equal(el('rate').disabled, false);

  player.openSpeedPicker();
  body.children[0].children.find(b => b.textContent==='1.25×').onclick({stopPropagation() {}});
  assert.equal(el('rate').value, '1.25');
  assert.deepEqual(transforms.at(-1), [1.25,-2]);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(player.rate(), 1.25);
  assert.equal(el('speedpick').textContent, '1.25×');
});
