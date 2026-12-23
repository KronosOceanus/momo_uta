const assert = require('node:assert/strict');
const test = require('node:test');
const vm = require('node:vm');
const {loadModule} = require('./helpers/frontend.cjs');

async function makeShortcuts(uid='u1'){
  let keydown, help;
  const document={
    addEventListener(type,fn){if(type==='keydown') keydown=fn;},
    removeEventListener(){},
    querySelector(){return null;},
    getElementById(id){return id==='shortcuthelp'?help:null;},
    createElement(){return {hidden:false,innerHTML:'',addEventListener(){},remove(){help=null;}};},
    body:{appendChild(element){help=element;}},
  };
  const module=await loadModule(vm.createContext({document}),'shortcuts.js');
  let toggles=0, played=0, muted=0;
  const seeks=[];
  module.mountShortcuts({
    playingUid:()=>uid,
    currentSongTime:()=>5,duration:()=>12,seekPlayback:time=>seeks.push(time),
    toggleAccompaniment:()=>{toggles++;},
    togglePlayPause:()=>{played++;},
    toggleMuted:()=>{muted++;},
    viewMode:()=> 'normal', editorLocked:()=>false,
    paintTransport(){},
  });
  return {key(key,target={tagName:'DIV'},mods={}){
    let prevented=false;
    keydown({key,target, ...mods, preventDefault(){prevented=true;}});
    return prevented;
  },toggles:()=>toggles,played:()=>played,muted:()=>muted,seeks,help:()=>help};
}

test('K toggles accompaniment inside the app but respects focus, modifiers, and repeat rules',async()=>{
  const shortcuts=await makeShortcuts();
  assert.equal(shortcuts.key('k'),true);
  assert.equal(shortcuts.key('K'),true);
  assert.equal(shortcuts.key('k',{tagName:'BUTTON'}),false);
  assert.equal(shortcuts.toggles(),2);
  assert.equal(shortcuts.key('k',{tagName:'DIV'},{altKey:true}),false);
  assert.equal(shortcuts.key('k',{tagName:'DIV'},{ctrlKey:true}),false);
  assert.equal(shortcuts.key('k',{tagName:'DIV'},{metaKey:true}),false);
  assert.equal(shortcuts.key('k',{tagName:'DIV'},{shiftKey:true}),false);
  assert.equal(shortcuts.key('k',{tagName:'DIV'},{repeat:true}),true);
  assert.equal(shortcuts.toggles(),2);
});

test('single-key toggles share repeat and bare-letter modifier rules',async()=>{
  const shortcuts=await makeShortcuts();
  assert.equal(shortcuts.key(' '),true);
  assert.equal(shortcuts.key(' ',{tagName:'DIV'},{repeat:true}),true);
  assert.equal(shortcuts.key(' ',{tagName:'DIV'},{shiftKey:true}),true);
  assert.equal(shortcuts.played(),1);
  assert.equal(shortcuts.key('m'),true);
  assert.equal(shortcuts.key('m',{tagName:'DIV'},{repeat:true}),true);
  assert.equal(shortcuts.key('M',{tagName:'DIV'},{shiftKey:true}),false);
  assert.equal(shortcuts.muted(),1);
});

test('K does not trigger while typing and shortcut help documents the app-only key',async()=>{
  const shortcuts=await makeShortcuts();
  assert.equal(shortcuts.key('k',{tagName:'INPUT'}),false);
  assert.equal(shortcuts.toggles(),0);
  shortcuts.key('?');
  assert.match(shortcuts.help().innerHTML,/<kbd>K<\/kbd>/);
  assert.match(shortcuts.help().innerHTML,/伴奏开关/);
});

test('Shift plus arrows routes ten-second seeks through player.seekPlayback',async()=>{
  const shortcuts=await makeShortcuts();
  assert.equal(shortcuts.key('ArrowLeft',{tagName:'DIV'},{shiftKey:true}),true);
  assert.equal(shortcuts.key('ArrowRight',{tagName:'DIV'},{shiftKey:true}),true);
  assert.deepEqual(shortcuts.seeks,[0,12]);
});
