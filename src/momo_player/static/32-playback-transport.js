/* 播放传输层：seek/按钮/速率/媒体键 */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
const PL=((window.__CFG||{}).player)||{};
function bindTransport(){
  const seek=document.getElementById('seek');
  let dragging=false;
  seek.addEventListener('mousedown', e=>{ dragging=true; NH.seekToClientX(e.clientX); });
  document.addEventListener('mousemove', e=>{ if(dragging) NH.seekToClientX(e.clientX); });
  document.addEventListener('mouseup', ()=>{ dragging=false; });
  document.getElementById('play2').onclick=()=>NH.togglePlayPause();
  document.getElementById('back10').onclick=()=>{ if(NH.PLAYING_UID===null) return;
    NH.playback.seekSong(Math.max(0, NH.playback.currentSongTime()-10)); };
  document.getElementById('fwd10').onclick=()=>{ if(NH.PLAYING_UID===null) return;
    NH.playback.seekSong(Math.min(NH.playback.duration(), NH.playback.currentSongTime()+10)); };
  document.getElementById('volume').oninput=e=>{ const v=NH.playback.setVolume(e.target.value); NH.playback.setMuted(v===0); NH.paintTransport(); };
  document.getElementById('mute').onclick=()=>{ NH.playback.toggleMuted(); NH.paintTransport(); };
  ['timeupdate','loadedmetadata','durationchange','play','pause','volumechange'].forEach(ev=>
    NH.au.addEventListener(ev, ()=>{ NH.paintTransport(); if(ev==='loadedmetadata') NH.paintTicks(); }));
}
function initRate(){
  const el=document.getElementById('rate');
  if(!el) return;
  el.min=PL.speed_min ?? 0.5;
  el.max=PL.speed_max ?? 1.25;
  el.step='any';
  const v=Math.min(+el.max, Math.max(+el.min, +el.value||1));
  el.value=v; if(typeof el.dispatchEvent==='function') el.dispatchEvent(new Event('input'));
}
function initMediaKeys(){
  NH.mediaPrev = () => NH.stepSong(-1);
  NH.mediaNext = () => NH.stepSong(1);
  NH.mediaToggle = () => NH.togglePlayPause();
}
Object.assign(NH, {transport:{bindTransport, initRate, initMediaKeys}});
})();
