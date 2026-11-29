/* 音频输出：只使用 Swift native helper；不再创建 WebAudio 引擎。 */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
const au = new NH.NativeAudioEngine();

function audioWake(){
  if(!NH.au || NH.au.paused) return;
  NH.au.resync?.();
}

if(typeof document!=='undefined' && document.addEventListener){
  document.addEventListener('visibilitychange', ()=>{
    if(document.hidden) NH.au?.freeze?.();
    else audioWake();
  });
}
if(typeof window!=='undefined' && window.addEventListener){
  window.addEventListener('focus', ()=>audioWake());
  window.addEventListener('pageshow', ()=>audioWake());
}

Object.assign(NH, {au});
})();
