/* 播放时间/seek 的唯一入口。UI 只读 snapshot，不再直接拼时间。 */
export function createPlaybackController({
  audio,
  getKey = () => 0,
  isLineLoopActive = () => false,
  closeLineLoop,
  reportClientError,
  showError,
  paintTransport,
  shouldDrawWaveFrame = () => false,
  drawWaveFrame,
  setTimeout: scheduleTimeout = (fn, ms) => setTimeout(fn, ms),
  clearTimeout: cancelTimeout = id => { if(typeof clearTimeout === 'function') clearTimeout(id); },
  requestAnimationFrame: requestFrame = typeof requestAnimationFrame === 'function'
    ? fn => requestAnimationFrame(fn) : undefined,
  cancelAnimationFrame: cancelFrame = typeof cancelAnimationFrame === 'function'
    ? id => cancelAnimationFrame(id) : undefined,
}) {
const TICK_MS = 16;

let pendingSeek=null;
let sourceTransition=null;
function snapshot(){
  const actualTime=audio ? Math.max(0, +audio.currentTime || 0) : 0;
  const songTime=pendingSeek && pendingSeek.url===audio?.src ? pendingSeek.target : actualTime;
  const duration=audio ? Math.max(0, +audio.duration || 0) : 0;
  if(sourceTransition){
    return {...sourceTransition.snapshot, error:audio?.lastError||''};
  }
  return {
    songTime,
    duration,
    playing:!!(audio && !audio.paused),
    ended:!!audio?.ended,
    rate:audio ? (+audio.playbackRate || 1) : 1,
    key:+(getKey() || 0),
    loop:!!audio?.loop,
    error:audio?.lastError || '',
  };
}
function beginSourceTransition(snapshot, token){
  sourceTransition={token,snapshot:{
    songTime:Math.max(0,+snapshot?.current||0),
    duration:Math.max(0,+snapshot?.duration||0),
    playing:!!snapshot?.playing,
    ended:!!snapshot?.ended,
    rate:+snapshot?.rate||1,
    key:+snapshot?.key||0,
    loop:!!snapshot?.loop,
    error:audio?.lastError||'',
  }};
}
function endSourceTransition(token){
  if(!sourceTransition || sourceTransition.token!==token) return false;
  sourceTransition=null;
  paintTransport?.();
  if(shouldDrawWaveFrame()) drawWaveFrame?.();
  return true;
}
function isSourceTransitioning(){ return !!sourceTransition; }
function currentSongTime(){ return snapshot().songTime; }
function currentDuration(){ return snapshot().duration; }
let seekSeq=0;
let desiredPlaying=false;
let intentSeq=0;
let seekDepth=0;
let internalPause=false;
function waitEvent(name, ms){
  return new Promise(resolve=>{
    let done=false, timer=0;
    const onEvent=()=>finish(true);
    const finish=(ok=false)=>{
      if(done) return;
      done=true;
      if(timer) cancelTimeout(timer);
      audio.removeEventListener(name, onEvent);
      resolve(ok);
    };
    audio.addEventListener(name, onEvent);
    timer=scheduleTimeout(()=>finish(false), ms);
  });
}
function seekFailed(e, timeout){
  const msg=timeout ? '跳转超时' : ('跳转失败：'+((e && e.message) || e || '未知错误'));
  reportClientError?.('playback_seek', msg, '', {});
  showError?.(msg);
}
async function seekSong(t){
  if(!audio) return false;
  let target=Math.max(0, +t || 0);
  const seq=++seekSeq;
  const url=audio.src;
  if(intentSeq===0 && seekDepth===0) desiredPlaying=!audio.paused;
  const intentAtStart=intentSeq;
  const wantPlaying=desiredPlaying;
  seekDepth++;
  const same=()=>seq===seekSeq && audio.src===url;
  const intentCurrent=()=>intentAtStart===intentSeq;
  pendingSeek={seq,target,url};
  try{
    if(wantPlaying){
      internalPause=true;
      audio.pause();
      internalPause=false;
    }
    await audio.preload();
    if(!same()) return false;
    if(audio.readyState<1 && !await waitEvent('canplay',900)){
      if(same()) seekFailed(null,true);
      return false;
    }
    if(!same()) return false;
    const duration=Math.max(0, +audio.duration || 0);
    if(duration > 0) target=Math.min(target, duration);
    const loopWasActive=!!(isLineLoopActive() && audio.loop && audio.loopEnd > audio.loopStart);
    const loopSpan=loopWasActive ? audio.loopEnd-audio.loopStart : 0;
    const seeked=waitEvent('seeked', 900);
    let seekPromise=null;
    if(typeof audio.seek==='function') seekPromise=audio.seek(target);
    else audio.currentTime=target;
    if(!await seeked){
      if(seekPromise) await seekPromise.catch(()=>{});
      if(same()) seekFailed(null,true);
      return false;
    }
    if(seekPromise) await seekPromise;
    if(!same()) return false;
    if(loopWasActive){
      const end=Math.min(audio.duration || (target+loopSpan), target+loopSpan);
      if(end > target + 0.05){
        await setLoop(target,end,target);
        if(!same()) return false;
      }else{
        closeLineLoop?.();
      }
    }
    if(wantPlaying && intentCurrent()) await audio.play();
    if(!same()) return false;
    paintTransport?.();
    return true;
  }catch(e){
    if(same()) seekFailed(e,false);
    return false;
  }finally{
    if(pendingSeek?.seq===seq) pendingSeek=null;
    seekDepth--;
    if(seekDepth===0 && intentCurrent()) desiredPlaying=wantPlaying;
    if(same()){
      paintTransport?.();
      if(shouldDrawWaveFrame()) drawWaveFrame?.();
    }
  }
}
function play(){
  desiredPlaying=true; intentSeq++;
  const p=audio ? audio.play() : Promise.resolve();
  return Promise.resolve(p).catch(e=>{
    desiredPlaying=false; intentSeq++;
    reportClientError?.('playback_play', e.message, '', {});
    showError?.('播放失败：'+e.message);
    throw e;
  });
}
function pause(){ desiredPlaying=false; intentSeq++; if(audio) return audio.pause(); }
function toggle(){
  if(!audio) return;
  if(audio.paused) return play();
  pause();
}
function setVolume(v){
  const n=Math.max(0, Math.min(1, +v || 0));
  if(audio) audio.volume=n;
  return n;
}
function getVolume(){ return audio ? audio.volume : 1; }
function setMuted(m){
  const v=!!m;
  if(audio) audio.muted=v;
  return v;
}
function getMuted(){ return !!audio?.muted; }
function toggleMuted(){ return setMuted(!getMuted()); }
function setLoop(start,end,from){ return audio?.setLoop ? audio.setLoop(start,end,from) : Promise.resolve(false); }
function clearLoop(){ return audio?.clearLoop ? audio.clearLoop() : Promise.resolve(false); }
function setTransform(rate,key){ return audio?.setTransform ? audio.setTransform(rate,key) : Promise.resolve(false); }
function resync(){ return audio?.resync ? audio.resync() : Promise.resolve(); }

let raf=0, last=0;
function stop(){
  if(raf) cancelFrame?.(raf);
  raf=0;
}
function frame(ts){
  raf=0;
  if(!audio || audio.paused){ stop(); return; }
  if(ts-last>=TICK_MS){
    last=ts;
    paintTransport?.();
    if(shouldDrawWaveFrame()) drawWaveFrame?.();
  }
  if(requestFrame && raf===0) raf=requestFrame(frame);
}
function kick(){
  if(!audio || audio.paused || raf) return;
  if(requestFrame){
    last=0;
    raf=requestFrame(frame);
  }
}
if(audio){
  ['play','playing','seeked','loadedmetadata'].forEach(ev=>audio.addEventListener(ev,kick));
  ['pause','ended','emptied'].forEach(ev=>audio.addEventListener(ev,stop));
}

return {snapshot, currentSongTime, duration:currentDuration,
        seekSong, play, pause, toggle,
        setVolume, getVolume, setMuted, getMuted, toggleMuted,
        setLoop, clearLoop, setTransform, resync, kick, stop,
        beginSourceTransition, endSourceTransition, isSourceTransitioning};
}

/* DOM lifecycle binding is separate from the engine and transport owners. */
export function mountPlaybackLifecycle({audio, playback, documentTarget, windowTarget}) {
  const wake = () => {
    if(!audio.paused) audio.resync();
  };
  const focus = () => {
    wake();
    playback.kick();
  };
  const visibility = () => {
    if(documentTarget.hidden) audio.freeze();
    else focus();
  };
  documentTarget?.addEventListener?.('visibilitychange', visibility);
  windowTarget?.addEventListener?.('focus', focus);
  windowTarget?.addEventListener?.('pageshow', wake);
  return {destroy(){
    documentTarget?.removeEventListener?.('visibilitychange', visibility);
    windowTarget?.removeEventListener?.('focus', focus);
    windowTarget?.removeEventListener?.('pageshow', wake);
  }};
}
