/* Swift 原生音频 helper 的前端 facade。只通过 Python /api/native_audio 通信。 */
export function createNativeAudio({
  authHeaders = headers => headers,
  fetch: fetchRequest = (path, opts) => fetch(path, opts),
  now = () => (typeof performance !== 'undefined' && performance.now)
    ? performance.now() : Date.now(),
  setTimeout: scheduleTimeout = (fn, ms) => setTimeout(fn, ms),
  clearTimeout: cancelTimeout = id => { if(typeof clearTimeout === 'function') clearTimeout(id); },
  setInterval: scheduleInterval = (fn, ms) => setInterval(fn, ms),
  clearInterval: cancelInterval = id => clearInterval(id),
  createAbortController = () => typeof AbortController === 'function' ? new AbortController() : null,
} = {}) {
const isSeq = n => Number.isSafeInteger(n) && n > 0;
const isEpoch = epoch => typeof epoch === 'string' && epoch.length > 0;
const eventKinds = new Set(['state','current','engine','ended','error']);

class NativeAudioEngine {
  constructor(){
    this.isNative=true;
    this._url=''; this._duration=0; this._current=0; this._ready=0;
    this._rate=1; this._pitch=0;
    this._loopStart=0; this._loopEnd=0;
    this._playing=false; this._ended=false; this._volume=1; this._muted=false;
    this._handlers={}; this._poll=0; this._busy=false;
    this._clockAt=0; this._chain=Promise.resolve();
    this._srcSeq=0; this._playSeq=0; this._loading=null;
    this._failed=false; this._recovering=false; this._recoverTries=0;
    this._stale=false; this._resyncing=false;
    this._engineRunning=true;
    this._abort=null;
    this._eventLoad=null; this._eventObserver=null;
    this._eventMode=false; this._acceptedSeq=0; this._lastSeekAck=0;
    this.lastError='';
  }
  addEventListener(type, fn){ (this._handlers[type] ||= []).push(fn); }
  removeEventListener(type, fn){ this._handlers[type]=(this._handlers[type]||[]).filter(f=>f!==fn); }
  _emit(type){
    (this._handlers[type]||[]).forEach(f=>{ try{ f(); }catch(e){} });
    const h=this['on'+type]; if(typeof h==='function'){ try{ h(); }catch(e){} }
  }
  _queue(fn){
    const p=this._chain.then(fn, fn);
    this._chain=p.catch(()=>{});
    return p;
  }
  _request(action,extra,ctrl){
    const opts={method:'POST',headers:authHeaders({'Content-Type':'application/json'}),
      body:JSON.stringify({action,...extra})};
    if(ctrl) opts.signal=ctrl.signal;
    return fetchRequest('/api/native_audio',opts);
  }
  async _call(action, extra, accept){
    const timeoutMs=5000, srcSeq=this._srcSeq;
    if(action==='load'){ this._stopEventObserver(); this._eventLoad=null; }
    let timer=0, timedOut=false, ctrl=null;
    try{
      ctrl=createAbortController();
      if(ctrl) this._abort=ctrl;
      const timeout=new Promise((_,reject)=>{
        timer=scheduleTimeout(()=>{
          timedOut=true;
          try{ ctrl?.abort(); }catch(e){}
          const e=new Error('原生音频请求超时');
          e.code='native_timeout';
          reject(e);
        }, timeoutMs);
      });
      const r=await Promise.race([this._request(action,extra,ctrl), timeout]);
      let d={};
      try{ d=await r.json(); }catch(e){}
      if(!r.ok || d.ok===false){
        const e=new Error(d.error || ('原生音频 HTTP '+r.status));
        e.code=d.kind || 'native_http';
        throw e;
      }
      if(!accept || accept()){
        this._observeReply(action,d);
        this._apply(d,action);
      }
      return d;
    }catch(e){
      if(e && e.name==='AbortError'){
        const err=new Error(timedOut ? '原生音频请求超时' : '原生音频请求已取消');
        err.code=timedOut ? 'native_timeout' : 'native_aborted';
        throw err;
      }
      throw e;
    }finally{
      if(timer) cancelTimeout(timer);
      if(this._abort===ctrl) this._abort=null;
    }
  }
  _now(){ return now(); }
  _stopEventObserver(){
    const observer=this._eventObserver;
    if(!observer) return;
    this._eventObserver=null;
    cancelInterval(observer.timer);
    try{ observer.abort?.abort(); }catch(e){}
  }
  _observeReply(action,d){
    const ipc=d?.ipc;
    if(action==='load'){
      this._stopEventObserver(); this._eventLoad=null;
      this._eventMode=false; this._acceptedSeq=0; this._lastSeekAck=0;
    }
    if(d?.ok!==true || ipc?.v!==1 || !isEpoch(ipc.epoch) || !isSeq(ipc.seq)) return;
    const load=this._eventLoad;
    if(action!=='load'){
      if(!load || ipc.epoch!==load.epoch || ipc.seq<=load.replySeq) return;
      load.replySeq=ipc.seq;
      if(ipc.load_id===load.id && this._eventObserver)
        this._eventObserver.cursor=Math.max(this._eventObserver.cursor,ipc.seq);
      if(ipc.load_id!==load.id) this._stopEventObserver();
      return;
    }
    if(!isSeq(ipc.load_id)) return;
    this._eventMode=true;
    this._eventLoad={epoch:ipc.epoch,id:ipc.load_id,replySeq:ipc.seq};
    const observer={epoch:ipc.epoch,loadId:ipc.load_id,cursor:ipc.seq,lastEvent:null,abort:null};
    observer.timer=scheduleInterval(()=>this._pollEvents(observer),250);
    this._eventObserver=observer;
  }
  async _pollEvents(o){
    if(this._eventObserver!==o || o.busy) return;
    o.busy=true; const after=o.cursor;
    try{
      o.abort=createAbortController();
      const r=await this._request('events',{epoch:o.epoch,after},o.abort);
      if(!r.ok || this._eventObserver!==o) return;
      const d=await r.json();
      if(this._eventObserver!==o || d?.ok!==true || typeof d.reset!=='boolean'
        || !Array.isArray(d.events) || !Number.isSafeInteger(d.cursor) || d.cursor<0) return;
      if(d.epoch!==o.epoch){ if(d.reset) this._stopEventObserver(); return; }
      if(d.reset){
        o.cursor=d.cursor; o.lastEvent=null;
        this.resync().catch(()=>{});
        return;
      }
      if(d.cursor<after) return;
      let lastSeq=after;
      for(const frame of d.events){
        if(frame?.v!==1 || frame.type!=='event' || !eventKinds.has(frame.event)
          || !isSeq(frame.seq) || frame.seq<=lastSeq || frame.seq>d.cursor
          || (frame.load_id!==null && !isSeq(frame.load_id))
          || ('cause_id' in frame && !isSeq(frame.cause_id))) continue;
        lastSeq=frame.seq;
        if(frame.load_id===o.loadId){
          o.lastEvent=frame;
          this._reduceState(frame,frame.seq,'event',frame.event);
        }
      }
      o.cursor=d.cursor;
    }catch(e){
      // Phase one is shadow-only: event transport errors do not alter playback.
    }finally{ o.busy=false; o.abort=null; }
  }
  _apply(d, action='status'){
    if(!d) return;
    const ipc=d.ipc, load=this._eventLoad;
    if(this._eventMode && ipc?.v===1 && isEpoch(ipc.epoch) && isSeq(ipc.seq)
      && load?.epoch===ipc.epoch && load.id===ipc.load_id){
      const accepted=this._reduceState(d,ipc.seq,'reply',action);
      if(action==='seek' && !accepted && this._lastSeekAck!==ipc.seq){
        this._lastSeekAck=ipc.seq; this._emit('seeked');
      }
      return;
    }
    if(this._eventMode && ipc?.v===1) return;
    if(Number.isFinite(d.duration)) this._duration=d.duration;
    if(Number.isFinite(d.rate)) this._rate=d.rate;
    if(Number.isFinite(d.pitch)) this._pitch=d.pitch;
    if(typeof d.loop==='boolean') this._loop=d.loop;
    if(Number.isFinite(d.loop_start)) this._loopStart=d.loop_start;
    if(Number.isFinite(d.loop_end)) this._loopEnd=d.loop_end;
    if(Number.isFinite(d.current)){ this._current=d.current; this._clockAt=this._now(); }
    if(d.state) this._playing=d.state==='playing';
    if(typeof d.engine==='boolean') this._engineRunning=d.engine;
    if(typeof d.ended==='boolean') this._ended=d.ended;
    if(this._ended) this._current=this._duration;
    if(this._playing && this._engineRunning===false){
      this._playing=false; this._stale=true; this._stopPoll();
      this.lastError='音频输出已变化，请重新播放';
      this._emit('pause'); this._emit('error');
    }
  }
  _reduceState(frame,seq,type,action=''){
    if(!this._eventMode || !isSeq(seq) || seq<=this._acceptedSeq) return false;
    const previous={playing:this._playing,ended:this._ended,current:this._current,
      duration:this._duration,engine:this._engineRunning};
    if(Number.isFinite(frame.duration)) this._duration=frame.duration;
    if(Number.isFinite(frame.rate)) this._rate=frame.rate;
    if(Number.isFinite(frame.pitch)) this._pitch=frame.pitch;
    if(typeof frame.loop==='boolean') this._loop=frame.loop;
    if(Number.isFinite(frame.loop_start)) this._loopStart=frame.loop_start;
    if(Number.isFinite(frame.loop_end)) this._loopEnd=frame.loop_end;
    if(Number.isFinite(frame.current)){ this._current=frame.current; this._clockAt=this._now(); }
    if(frame.state==='playing'||frame.state==='paused'||frame.state==='ended') this._playing=frame.state==='playing';
    if(frame.event==='ended') this._playing=false;
    if(typeof frame.engine==='boolean') this._engineRunning=frame.engine;
    if(typeof frame.ended==='boolean') this._ended=frame.ended;
    if(this._ended) this._current=this._duration;
    this._acceptedSeq=seq;
    const engineLost=previous.engine!==false && this._engineRunning===false;
    const naturalEnd=!previous.ended && this._ended;
    if(engineLost){
      this._playing=false; this._ended=false; this._stale=true;
      this.lastError='音频输出已变化，请重新播放';
      this._emit('pause'); this._emit('error');
    }else if(previous.playing!==this._playing && !naturalEnd){
      if(this._playing){ this._emit('play'); this._emit('playing'); }
      else this._emit('pause');
    }
    if(naturalEnd){ this._emit('ended'); this._emit('pause'); }
    if(previous.current!==this._current || previous.duration!==this._duration) this._emit('timeupdate');
    if(type==='reply' && action==='seek' && this._lastSeekAck!==seq){
      this._lastSeekAck=seq; this._emit('seeked');
    }
    if(type==='event' && frame.event==='error'
      && !(frame.code==='native_engine_stopped' && previous.engine===false)){
      this.lastError=frame.error || '原生音频操作失败'; this._emit('error');
    }
    return true;
  }
  get src(){ return this._url; }
  set src(u){
    u=String(u||'');
    if(u===this._url) return;
    if(this._abort){ try{ this._abort.abort(); }catch(e){} this._abort=null; }
    this._stopEventObserver(); this._eventLoad=null;
    this._srcSeq++; this._playSeq++;
    this._url=u; this._duration=0; this._current=0; this._ready=0;
    this._playing=false; this._ended=false; this._loading=null;
    this._rate=1; this._pitch=0; this._loop=false;
    this._loopStart=0; this._loopEnd=0;
    this._failed=false; this._recovering=false; this._recoverTries=0; this.lastError='';
    this._stale=false; this._resyncing=false; this._abort=null;
    this._stopPoll();
  }
  get duration(){ return this._duration; }
  get readyState(){ return this._ready; }
  get paused(){ return !this._playing; }
  get ended(){ return this._ended; }
  get currentTime(){
    if(this._stale) return this._current;
    if(this._playing && !this._ended){
      const dt=(this._now()-this._clockAt)/1000;
      // 定时器被系统暂停后不要用一个巨大的 elapsed 外推
      if(dt > 0.8) return this._current;
      return Math.min(this._duration||Infinity, this._current+Math.max(0,dt));
    }
    return this._current;
  }
  set currentTime(t){ this.seek(t); }
  get volume(){ return this._volume; }
  set volume(v){
    this._volume=Math.max(0,Math.min(1,+v||0));
    this._queue(()=>this._call('volume',{value:this._muted?0:this._volume})).catch(()=>{});
  }
  get muted(){ return this._muted; }
  set muted(m){
    this._muted=!!m;
    this._queue(()=>this._call('volume',{value:this._muted?0:this._volume})).catch(()=>{});
  }
  get playbackRate(){ return this._rate; }
  set playbackRate(v){ this.setTransform(+v || 1, this._pitch / 100).catch(()=>{}); }
  get loop(){ return !!this._loop; }
  get loopStart(){ return this._loopStart; }
  get loopEnd(){ return this._loopEnd; }
  setLoop(start, end, from){
    const seq=this._srcSeq, url=this._url;
    const s=Math.max(0,+start||0), e=Math.max(0,+end||0);
    const f=from==null ? s : Math.max(0,+from||0);
    this._loop=true; this._loopStart=s; this._loopEnd=e;
    return this._queue(()=>{
      if(seq!==this._srcSeq || url!==this._url) return null;
      return this._call('loop',{start:s, end:e, from:f},
        ()=>seq===this._srcSeq && url===this._url);
    });
  }
  clearLoop(){
    const seq=this._srcSeq, url=this._url;
    this._loop=false; this._loopStart=0; this._loopEnd=0;
    return this._queue(()=>{
      if(seq!==this._srcSeq || url!==this._url) return null;
      return this._call('clear_loop',{},()=>seq===this._srcSeq && url===this._url);
    });
  }
  setTransform(rate, key){
    const seq=this._srcSeq, url=this._url;
    this._rate=Math.max(0.5, Math.min(1.25, +rate || 1));
    this._pitch=Math.max(-1200, Math.min(1200, (+key || 0) * 100));
    return this._queue(()=>{
      if(seq!==this._srcSeq || url!==this._url) return null;
      return this._call('transform',{rate:this._rate, key:this._pitch/100},
        ()=>seq===this._srcSeq && url===this._url).then(d=>{
          if(seq!==this._srcSeq || url!==this._url) return null;
          return d;
        });
    });
  }

  freeze(){
    if(this._stale || !this._playing) return;
    this._current=this.currentTime;
    this._clockAt=this._now();
    this._stale=true;
    this._stopPoll();
  }
  async resync(){
    if(this._resyncing || !this._url) return;
    this._resyncing=true;
    this._stale=true;
    this._clockAt=this._now();
    const seq=this._srcSeq;
    try{
      const d=await this._queue(()=>{
        if(seq!==this._srcSeq) return null;
        return this._call('status',{},()=>seq===this._srcSeq);
      });
      if(!d || seq!==this._srcSeq) return;
      this._stale=false;
      if(this._playing) this._startPoll();
      this._emit('timeupdate');
    }catch(e){
      this._stale=false;
      if(this._recoverable(e)) await this._recover(e);
    }finally{
      this._resyncing=false;
    }
  }
  _recoverable(e){
    return !!e && (e.code==='helper_dead' || e.code==='helper_timeout'
      || e.code==='helper_bad_response' || e.code==='native_timeout');
  }
  _fatal(e){
    if(this._failed) return;
    this._failed=true;
    this.lastError=(e && e.message) || '原生音频不可用';
    this._playing=false; this._stopPoll();
    this._emit('error');
  }
  async _recover(e){
    if(this._failed || this._recovering || !this._recoverable(e)) return false;
    if(this._recoverTries>=1){ this._fatal(e); return false; }
    const src=this._url, cur=this.currentTime, wasPlaying=this._playing;
    const seq=this._srcSeq, playSeq=this._playSeq;
    if(!src) return false;
    this._recovering=true; this._recoverTries++;
    this._stopPoll(); this._playing=false; this._ready=0; this._loading=null;
    const current=()=>seq===this._srcSeq && playSeq===this._playSeq;
    try{
      if(!current()) return false;
      await this._queue(()=>this._load(seq, src));
      if(!current()) return false;
      this._ready=4;
      await this._queue(()=>{
        if(!current()) return null;
        return this._call('seek',{seconds:cur},current);
      });
      if(!current()) return false;
      if(this._loop && this._loopEnd>this._loopStart){
        await this._queue(()=>{
          if(!current()) return null;
          return this._call('loop',{start:this._loopStart, end:this._loopEnd, from:cur},current);
        });
      }
      if(!current()) return false;
      if(wasPlaying){
        await this._queue(()=>{
          if(!current()) return null;
          return this._call('play',{},current);
        });
        if(!current()) return false;
        this._playing=true;
        this._startPoll();
        this._emit('play'); this._emit('playing');
      }
      this._emit('recovered');
      return true;
    }catch(err){
      this._fatal(err);
      return false;
    }finally{
      this._recovering=false;
    }
  }
  _load(seq, url){
    const current=()=>seq===this._srcSeq && url===this._url;
    const from=this.currentTime;
    if(!url || !current()) return Promise.resolve(null);
    return this._call('load',{src:url},current).then(async d=>{
      if(!current()) return null;
      if(this._rate!==1 || this._pitch!==0){
        await this._call('transform',{rate:this._rate, key:this._pitch/100},current);
      }
      if(this._loop && this._loopEnd>this._loopStart){
        await this._call('loop',{start:this._loopStart, end:this._loopEnd, from},current);
      }
      if(!current()) return null;
      this._ready=4;
      this._emit('loadedmetadata'); this._emit('durationchange'); this._emit('canplay');
      return d;
    }).catch(e=>{
      if(!current()) return null;
      throw e;
    });
  }
  preload(){
    if(this._ready>=1) return Promise.resolve();
    if(!this._url) return Promise.resolve();
    if(this._loading) return this._loading;
    const seq=this._srcSeq, url=this._url;
    const p=this._queue(()=>this._load(seq,url));
    this._loading=p;
    p.then(()=>{ if(this._loading===p) this._loading=null; },
           (e)=>{ if(this._loading===p) this._loading=null;
                  if(!this._recoverable(e)) this._fatal(e); });
    return p;
  }
  async play(){
    const playSeq=++this._playSeq;
    const seq=this._srcSeq, url=this._url;
    await this.preload();
    const current=()=>playSeq===this._playSeq && seq===this._srcSeq && url===this._url;
    if(!current() || this._ready<1) return;
    const d=await this._queue(()=>{
      if(!current()) return null;
      return this._call('play',{},current);
    });
    if(!d || !current()) return;
    if(!this._eventMode){ this._emit('play'); this._emit('playing'); this._startPoll(); }
  }
  pause(){
    const seq=this._srcSeq, url=this._url;
    this._playSeq++;
    if(!this._eventMode){
      this._stale=false;
      this._current=this.currentTime; this._clockAt=this._now();
      this._playing=false; this._stopPoll(); this._emit('pause');
    }
    const p=this._queue(()=>this._call('pause',{},()=>seq===this._srcSeq && url===this._url));
    return p.catch(e=>{ if(seq===this._srcSeq && url===this._url) this._fatal(e); throw e; });
  }
  seek(t){
    const seq=this._srcSeq, url=this._url;
    const v=Math.max(0, Math.min(this._duration||Infinity, +t||0));
    if(seq!==this._srcSeq || url!==this._url) return Promise.resolve(null);
    if(!this._eventMode){ this._stale=false; this._current=v; this._clockAt=this._now(); }
    const p=this._queue(()=>{
      if(seq!==this._srcSeq || url!==this._url) return null;
      return this._call('seek',{seconds:v},
        ()=>seq===this._srcSeq && url===this._url);
    }).catch(e=>{
      if(seq===this._srcSeq && url===this._url){
        this.lastError=(e && e.message) || 'seek failed'; this._fatal(e);
      }
      throw e;
    });
    if(!this._eventMode) this._emit('seeked');
    return p;
  }
  _startPoll(){
    if(this._eventMode || this._poll) return;
    const seq=this._srcSeq;
    this._poll=scheduleInterval(async()=>{
      if(this._busy) return;
      if(seq!==this._srcSeq){ this._stopPoll(); return; }
      this._busy=true;
      try{
        const d=await this._queue(()=>{
          if(seq!==this._srcSeq) return null;
          return this._call('status',{},()=>seq===this._srcSeq);
        });
        if(!d || seq!==this._srcSeq) return;
        this._emit('timeupdate');
        if(d.ended || d.state==='ended'){
          this._playing=false; this._ended=true; this._stopPoll();
          this._emit('ended'); this._emit('pause');
        }
      }catch(e){
        if(!this._failed && this._recoverable(e)) this._recover(e);
      }
      finally{ this._busy=false; }
    },100);
  }
  _stopPoll(){ if(this._poll){ cancelInterval(this._poll); this._poll=0; } }
}

return new NativeAudioEngine();
}
