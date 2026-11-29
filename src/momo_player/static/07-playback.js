/* 播放时间/seek 的唯一入口。UI 只读 snapshot，不再直接拼时间。 */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
const TICK_MS = 16;

function snapshot(){
  const au=NH.au;
  const songTime=au ? Math.max(0, +au.currentTime || 0) : 0;
  const duration=au ? Math.max(0, +au.duration || 0) : 0;
  return {
    songTime,
    duration,
    playing:!!(au && !au.paused),
    ended:!!(au && au.ended),
    rate:au ? (+au.playbackRate || 1) : 1,
    key:+(NH.KEY || 0),
    loop:!!(au && au._loop),
    error:NH.au && NH.au.lastError ? NH.au.lastError : '',
  };
}
function currentSongTime(){ return snapshot().songTime; }
function currentDuration(){ return snapshot().duration; }
let seekSeq=0;
let desiredPlaying=false;
let seekDepth=0;
let internalPause=false;
function waitEvent(name, ms, au){
  au=au || NH.au;
  return new Promise(resolve=>{
    let done=false, timer=0;
    const onEvent=()=>finish(true);
    const finish=(ok=false)=>{
      if(done) return;
      done=true;
      if(timer && typeof clearTimeout==='function') clearTimeout(timer);
      au.removeEventListener(name, onEvent);
      resolve(ok);
    };
    au.addEventListener(name, onEvent);
    timer=setTimeout(()=>finish(false), ms);
  });
}
function seekFailed(e, timeout){
  const msg=timeout ? '跳转超时' : ('跳转失败：'+((e && e.message) || e || '未知错误'));
  NH.reportClientError?.('playback_seek', msg, '' , {});
  NH.done?.(msg);
}
async function seekSong(t){
  const au=NH.au;
  if(!au) return false;
  let target=Math.max(0, +t || 0);
  const seq=++seekSeq;
  const url=au.src;
  if(seekDepth===0) desiredPlaying=!au.paused;
  const wantPlaying=desiredPlaying;
  seekDepth++;
  const same=()=>seq===seekSeq && au.src===url;
  try{
    if(wantPlaying){
      internalPause=true;
      au.pause();
      internalPause=false;
    }
    await au.preload();
    if(!same()) return false;
    if(au.readyState<1 && !await waitEvent('canplay',900,au)){
      if(same()) seekFailed(null,true);
      return false;
    }
    if(!same()) return false;
    const duration=Math.max(0, +au.duration || 0);
    if(duration > 0) target=Math.min(target, duration);
    const loopWasActive=!!(NH.loop && au._loop && au._loopEnd > au._loopStart);
    const loopSpan=loopWasActive ? au._loopEnd-au._loopStart : 0;
    const seeked=waitEvent('seeked', 900, au);
    let seekPromise=null;
    if(typeof au.seek==='function') seekPromise=au.seek(target);
    else au.currentTime=target;
    if(!await seeked){
      if(seekPromise) await seekPromise.catch(()=>{});
      if(same()) seekFailed(null,true);
      return false;
    }
    if(seekPromise) await seekPromise;
    if(!same()) return false;
    if(loopWasActive){
      const end=Math.min(au.duration || (target+loopSpan), target+loopSpan);
      if(end > target + 0.05){
        await setLoop(target,end,target);
        if(!same()) return false;
      }else{
        NH.closeLineLoop?.();
      }
    }
    if(wantPlaying) await au.play();
    if(!same()) return false;
    if(typeof NH.paintTransport==='function') NH.paintTransport();
    return true;
  }catch(e){
    if(same()) seekFailed(e,false);
    return false;
  }finally{
    seekDepth--;
    if(seekDepth===0) desiredPlaying=!au.paused;
  }
}
function play(){
  desiredPlaying=true;
  const p=NH.au ? NH.au.play() : Promise.resolve();
  return Promise.resolve(p).catch(e=>{
    desiredPlaying=false;
    NH.reportClientError?.('playback_play', e.message, '', {});
    NH.done?.('播放失败：'+e.message);
    throw e;
  });
}
function pause(){ desiredPlaying=false; if(NH.au) NH.au.pause(); }
function toggle(){
  if(!NH.au) return;
  if(NH.au.paused) return play();
  pause();
}
function setVolume(v){
  const n=Math.max(0, Math.min(1, +v || 0));
  if(NH.au) NH.au.volume=n;
  return n;
}
function getVolume(){ return NH.au ? NH.au.volume : 1; }
function setMuted(m){
  const v=!!m;
  if(NH.au) NH.au.muted=v;
  return v;
}
function getMuted(){ return !!(NH.au && NH.au.muted); }
function toggleMuted(){ return setMuted(!getMuted()); }
function setLoop(start,end,from){ return NH.au?.setLoop ? NH.au.setLoop(start,end,from) : Promise.resolve(false); }
function clearLoop(){ return NH.au?.clearLoop ? NH.au.clearLoop() : Promise.resolve(false); }
function setTransform(rate,key){ return NH.au?.setTransform ? NH.au.setTransform(rate,key) : Promise.resolve(false); }
function resync(){ return NH.au?.resync ? NH.au.resync() : Promise.resolve(); }

let raf=0, last=0;
function stop(){
  if(raf && typeof cancelAnimationFrame==='function') cancelAnimationFrame(raf);
  raf=0;
}
function frame(ts){
  raf=0;
  if(!NH.au || NH.au.paused){ stop(); return; }
  if(ts-last>=TICK_MS){
    last=ts;
    if(typeof NH.paintTransport==='function') NH.paintTransport();
    if(NH.WAVE && NH.VIEW_MODE==='lrc' && NH.isSelfPlaying?.()
       && typeof NH.drawWaveFrame==='function') NH.drawWaveFrame();
  }
  if(typeof requestAnimationFrame==='function' && raf===0)
    raf=requestAnimationFrame(frame);
}
function kick(){
  if(!NH.au || NH.au.paused || raf) return;
  if(typeof requestAnimationFrame==='function'){
    last=0;
    raf=requestAnimationFrame(frame);
  }
}
function bind(){
  if(!NH.au) return;
  ['play','playing','seeked','loadedmetadata'].forEach(ev=>NH.au.addEventListener(ev,kick));
  ['pause','ended','emptied'].forEach(ev=>NH.au.addEventListener(ev,stop));
  NH.au.addEventListener('play',()=>{ if(seekDepth===0) desiredPlaying=true; });
  NH.au.addEventListener('pause',()=>{
    if(seekDepth===0 && !internalPause) desiredPlaying=false;
  });
  if(typeof window!=='undefined' && window.addEventListener)
    window.addEventListener('focus',kick);
  if(typeof document!=='undefined' && document.addEventListener)
    document.addEventListener('visibilitychange',()=>{ if(!document.hidden) kick(); });
}
bind();

NH.playback = {snapshot, currentSongTime, duration:currentDuration,
               seekSong, play, pause, toggle,
               setVolume, getVolume, setMuted, getMuted, toggleMuted,
               setLoop, clearLoop, setTransform, resync, kick, stop};
})();
