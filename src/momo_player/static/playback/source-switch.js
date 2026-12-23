/* Ordered, cancelable source change that preserves the live playback state. */
export function createSourceSwitcher({audio, metadataTimeoutMs=8000,
  scheduleTimeout=(fn,ms)=>setTimeout(fn,ms), cancelTimeout=id=>clearTimeout(id)}) {
  let sequence=0;
  let pending=null;

  function capture(key=0){
    return {
      src:String(audio?.src||''),
      current:Math.max(0,+audio?.currentTime||0),
      duration:Math.max(0,+audio?.duration||0),
      playing:!!audio && !audio.paused && !audio.ended,
      ended:!!audio?.ended,
      rate:+audio?.playbackRate||1,
      key:+key||0,
      loop:!!audio?.loop,
      loopStart:Math.max(0,+audio?.loopStart||0),
      loopEnd:Math.max(0,+audio?.loopEnd||0),
      volume:Math.max(0,Math.min(1,+audio?.volume||0)),
      muted:!!audio?.muted,
    };
  }

  function current(token, isCurrent){ return token===sequence && !!isCurrent(); }
  function sourceKind(source){
    return /(?:[?&])source=accompaniment(?:&|$)/.test(String(source||''))
      ? 'accompaniment' : 'mix';
  }

  async function preload(token, isCurrent){
    if(typeof audio?.preload!=='function') return;
    let timer;
    try{
      await Promise.race([
        Promise.resolve().then(()=>{
          if(!current(token,isCurrent)) throw new Error('音源切换已失效');
          return audio.preload();
        }),
        new Promise((_,reject)=>{
          timer=scheduleTimeout(()=>reject(new Error('音频加载超时')),metadataTimeoutMs);
        }),
      ]);
    }finally{
      if(timer!==undefined) cancelTimeout(timer);
    }
    if(!current(token,isCurrent)) throw new Error('音源切换已失效');
  }

  async function restore(snapshot, source, token, isCurrent){
    // Keep this check immediately before the side effect: a stale rollback must
    // never write its URL after a newer transaction has taken ownership.
    if(!current(token,isCurrent)) throw new Error('音源切换已失效');
    audio.src=source;
    let loaded=false;
    try{
      await preload(token,isCurrent);
      if(!current(token,isCurrent)) throw new Error('音源切换已失效');
      loaded=true;
      const duration=Math.max(0,+audio.duration||0);
      const position=duration>0?Math.min(snapshot.current,duration):snapshot.current;
      const seekResult=typeof audio.seek==='function'
        ? await audio.seek(position)
        : (audio.currentTime=position);
      if(seekResult===null || !current(token,isCurrent)) throw new Error('seek 已失效');
      if(typeof audio.setTransform==='function'){
        const transformed=await audio.setTransform(snapshot.rate,snapshot.key);
        if(transformed===null || !current(token,isCurrent)) throw new Error('transform 已失效');
      }else{
        audio.playbackRate=snapshot.rate;
      }
      if(snapshot.loop && typeof audio.setLoop==='function'){
        const start=duration>0?Math.min(snapshot.loopStart,duration):snapshot.loopStart;
        const end=duration>0?Math.min(snapshot.loopEnd,duration):snapshot.loopEnd;
        if(end>start){
          const loopResult=await audio.setLoop(start,end,Math.max(start,Math.min(position,end)));
          if(loopResult===null || !current(token,isCurrent)) throw new Error('loop 已失效');
        }else if(typeof audio.clearLoop==='function'){
          await audio.clearLoop();
          if(!current(token,isCurrent)) throw new Error('loop 已失效');
        }
      }
      if(typeof audio.applyVolume==='function'){
        const volumeResult=await audio.applyVolume(snapshot.volume,snapshot.muted);
        if(volumeResult===null || !current(token,isCurrent)) throw new Error('volume 已失效');
      }else{
        audio.volume=snapshot.volume;
        audio.muted=snapshot.muted;
      }
      if(snapshot.playing && !snapshot.ended){
        await audio.play();
        if(!current(token,isCurrent)) throw new Error('play 已失效');
      }
      return {loaded:true};
    }catch(error){
      error.sourceLoaded=loaded;
      throw error;
    }
  }

  async function switchTo(source, {key=0, getCurrentTime, getDuration,
    isCurrent=()=>true, onBegin=()=>{}, onFinish=()=>{}}={}){
    const token=++sequence;
    // A rapid second click inherits the original capture instead of sampling a
    // half-loaded source whose time has already reset to zero.
    const snapshot=pending?.snapshot || capture(key);
    if(!pending && typeof getCurrentTime==='function')
      snapshot.current=Math.max(0,+getCurrentTime()||0);
    if(!pending && typeof getDuration==='function')
      snapshot.duration=Math.max(0,+getDuration()||0);
    pending={token,snapshot,onFinish};
    onBegin(snapshot,token);
    const staleResult=()=>{
      const result={ok:false,stale:true,rolledBack:false,finalSource:null};
      // If the caller invalidated only its own intent (without starting a new
      // source transaction), release this transaction's freeze exactly once.
      if(pending?.token===token){
        const finish=pending.onFinish;
        pending=null;
        finish(result,token);
      }
      return result;
    };
    try{
      await restore(snapshot,source,token,isCurrent);
      if(!current(token,isCurrent)) return staleResult();
      const result={ok:true,stale:false,rolledBack:false,finalSource:sourceKind(source)};
      pending=null;
      onFinish(result,token);
      return result;
    }catch(error){
      if(!current(token,isCurrent)) return staleResult();
      let rolledBack=false, rollbackError=null, pauseError=null;
      let finalSource=error.sourceLoaded?sourceKind(source):null;
      if(snapshot.src){
        try{
          await restore(snapshot,snapshot.src,token,isCurrent);
          rolledBack=true;
          finalSource=sourceKind(snapshot.src);
        }catch(error2){
          rollbackError=error2;
          // The rollback wrote snapshot.src before awaiting preload. Once that
          // attempt begins, the target source is no longer a confirmed final
          // source; only a successful rollback load can restore certainty.
          finalSource=error2.sourceLoaded?sourceKind(snapshot.src):null;
        }
      }
      if(!current(token,isCurrent)) return staleResult();
      if(!finalSource){
        try{
          if(!current(token,isCurrent)) return staleResult();
          await audio?.pause?.();
          if(!current(token,isCurrent)) return staleResult();
        }catch(error2){ pauseError=error2; }
      }
      const result={ok:false,stale:false,rolledBack,finalSource,error};
      if(rollbackError) result.rollbackError=rollbackError;
      if(pauseError) result.pauseError=pauseError;
      pending=null;
      onFinish(result,token);
      return result;
    }
  }

  function invalidate(){
    const previous=pending;
    sequence++;
    pending=null;
    if(previous){
      previous.onFinish({ok:false,stale:true,rolledBack:false,finalSource:null},previous.token);
    }
  }
  return {capture, switchTo, invalidate, isPending:()=>!!pending,
    get sequence(){return sequence;}};
}
