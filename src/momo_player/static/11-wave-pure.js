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
Object.assign(NH, {clampStart, waveMarker, spanText});
})();
