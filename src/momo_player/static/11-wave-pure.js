/* 波形纯函数：只用 NH 状态，不直接绑定 DOM */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
function clampStart(st, span){
  const dur=(NH.WAVE && NH.WAVE.duration) || 0;
  return Math.max(0, Math.min(Math.max(0, dur-span), st));
}
function waveMarker(idx){
  const v=NH.WMARK[idx]; return v==null ? 0 : v;
}
function spanText(v){ return (Math.round(v*10)/10).toString().replace(/\.0$/,'')+'s'; }

function waveStep(delta){
  if(!NH.S) return;
  const self=NH.isSelfPlaying();
  const base=self ? NH.playback.currentSongTime() : waveMarker(NH.S.uid);
  const dur=self ? NH.playback.duration() : ((NH.WAVE&&NH.WAVE.duration)||NH.S.duration||0);
  const t=Math.max(0, dur ? Math.min(dur, base+delta) : base+delta);
  NH.WMARK[NH.S.uid]=t; NH.MARK=t;
  if(self) NH.playback.seekSong(t);
  else { NH.paintTicks?.(); NH.drawWaveFrame?.(); }
}
function viewStart(){
  const view=NH.VIEW||(NH.VIEW={span:5});
  const dur=(NH.WAVE&&NH.WAVE.duration)||0;
  const span=Math.min(view.span, dur||view.span);
  if(!NH.FOLLOW) return {start:clampStart(NH.PAN_START, span), span};
  let s0=NH.waveTime()-span/2;
  s0=Math.max(0, Math.min((dur||0)-span, s0));
  return {start:s0, span};
}
Object.assign(NH, {clampStart, waveMarker, spanText, waveStep, viewStart});
})();
