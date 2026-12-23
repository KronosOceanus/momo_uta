const assert = require('node:assert/strict');
const test = require('node:test');
const vm = require('node:vm');
const {loadModule} = require('./helpers/frontend.cjs');

test('transport back/fwd controls call player-relative seek after binding', async()=>{
  const elements=new Map();
  const make=()=>({onclick:null,oninput:null,addEventListener(){},classList:{},contains(){return false;}});
  for(const id of ['seek','play2','back10','fwd10','volume','mute','rate','keypick','speedpick']) elements.set(id,make());
  const document={getElementById:id=>elements.get(id),addEventListener(){},querySelector(){return null;}};
  const audio={addEventListener(){}};
  const {createTransportEvents}=await loadModule(vm.createContext({document}), 'playback/transport-events.js');
  const relative=[];
  const player={playingUid:()=> 'a',playingItem:()=>({uid:'a'}),rate:()=>1,playMode:()=> 'list',idxAt(){},highlight(){},commitAudio(){},playFromStart(){},
    togglePlayPause(){},syncPlayBtn(){},paintTransport(){},paintTicks(){},seekToClientX(){},seekPlayback(){},seekBy:delta=>relative.push(delta),closeValueMenu(){},
    applySpeed(){},openKeyPicker(){},openSpeedPicker(){},setKeyUI(){},setSpeedUI(){},stepPlaying(){},stepSong(){},toggleLineLoop(){}};
  const transport=createTransportEvents({audio,controller:{setVolume(){},setMuted(){},toggleMuted(){}},player,
    viewedSong:()=>({uid:'a'}),readerLines:()=>[],viewMode:()=>'normal',currentLine:()=>-1,resetReaderScroll(){},waveformHasData:()=>false,drawWave(){},done(){}});
  transport.bindTransport();
  elements.get('back10').onclick();
  elements.get('fwd10').onclick();
  assert.deepEqual(relative,[-10,10]);
});
