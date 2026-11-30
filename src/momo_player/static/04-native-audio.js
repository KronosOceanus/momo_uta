/* Swift 原生音频 helper 的前端 facade。只通过 Python /api/native_audio 通信。 */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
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
    this.lastError='';
  }
  addEventListener(type, fn){ (this._handlers[type] ||= []).push(fn); }
  removeEventListener(type, fn){ this._handlers[type]=(this._handlers[type]||[]).filter(f=>f!==fn); }
  _emit(type){
    (this._handlers[type]||[]).forEach(f=>{ try{ f(); }catch(e){} });
    const h=this['on'+type]; if(typeof h==='function'){ try{ h(); }catch(e){} }
  }
  _headers(){
    const h={'Content-Type':'application/json'};
    const token=NH.TOKEN || (typeof window.__MOMO_TOKEN==='string'?window.__MOMO_TOKEN:'');
    if(token) h['X-Momo-Token']=token;
    return h;
  }
  _queue(fn){
    const p=this._chain.then(fn, fn);
    this._chain=p.catch(()=>{});
    return p;
  }
  async _call(action, extra, accept){
    const timeoutMs=5000;
    let timer=0, timedOut=false, ctrl=null;
    try{
      if(typeof AbortController==='function'){
        ctrl=new AbortController();
        this._abort=ctrl;
      }
      const opts={method:'POST',headers:this._headers(),
        body:JSON.stringify(Object.assign({action},extra||{}))};
      if(ctrl) opts.signal=ctrl.signal;
      const timeout=new Promise((_,reject)=>{
        timer=setTimeout(()=>{
          timedOut=true;
          try{ ctrl?.abort(); }catch(e){}
          const e=new Error('原生音频请求超时');
          e.code='native_timeout';
          reject(e);
        }, timeoutMs);
      });
      const r=await Promise.race([fetch('/api/native_audio',opts), timeout]);
      let d={};
      try{ d=await r.json(); }catch(e){}
      if(!r.ok || d.ok===false){
        const e=new Error(d.error || ('原生音频 HTTP '+r.status));
        e.code=d.kind || 'native_http';
        throw e;
      }
      if(!accept || accept()) this._apply(d);
      return d;
    }catch(e){
      if(e && e.name==='AbortError'){
        const err=new Error(timedOut ? '原生音频请求超时' : '原生音频请求已取消');
        err.code=timedOut ? 'native_timeout' : 'native_aborted';
        throw err;
      }
      throw e;
    }finally{
      if(timer && typeof clearTimeout==='function') clearTimeout(timer);
      if(this._abort===ctrl) this._abort=null;
    }
  }
  _now(){ return (typeof performance!=='undefined' && performance.now)
    ? performance.now() : Date.now(); }
  _apply(d){
    if(!d) return;
    if(Number.isFinite(d.duration)) this._duration=d.duration;
    if(Number.isFinite(d.rate)) this._rate=d.rate;
    if(Number.isFinite(d.pitch)) this._pitch=d.pitch;
    if(typeof d.loop==='boolean') this._loop=d.loop;
    if(Number.isFinite(d.loop_start)) this._loopStart=d.loop_start;
    if(Number.isFinite(d.loop_end)) this._loopEnd=d.loop_end;
    if(Number.isFinite(d.current)){
      this._current=d.current; this._clockAt=this._now();
    }
    if(d.state) this._playing=d.state==='playing';
    if(typeof d.engine==='boolean') this._engineRunning=d.engine;
    if(typeof d.ended==='boolean') this._ended=d.ended;
    if(this._ended) this._current=this._duration;
    if(this._playing && this._engineRunning===false){
      this._playing=false;
      this._stale=true;
      this._stopPoll();
      this.lastError='音频输出已变化，请重新播放';
      this._emit('pause');
      this._emit('error');
    }
  }
  get src(){ return this._url; }
  set src(u){
    u=String(u||'');
    if(u===this._url) return;
    if(this._abort){ try{ this._abort.abort(); }catch(e){} this._abort=null; }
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
    this._emit('play'); this._emit('playing');
    this._startPoll();
  }
  pause(){
    this._playSeq++;
    this._stale=false;
    this._current=this.currentTime; this._clockAt=this._now();
    this._queue(()=>this._call('pause')).catch(()=>{});
    this._playing=false; this._stopPoll(); this._emit('pause');
  }
  seek(t){
    const seq=this._srcSeq, url=this._url;
    const v=Math.max(0, Math.min(this._duration||Infinity, +t||0));
    if(seq!==this._srcSeq || url!==this._url) return Promise.resolve(null);
    this._stale=false;
    this._current=v; this._clockAt=this._now();
    const p=this._queue(()=>{
      if(seq!==this._srcSeq || url!==this._url) return null;
      return this._call('seek',{seconds:v},
        ()=>seq===this._srcSeq && url===this._url);
    }).catch(e=>{
      if(seq===this._srcSeq && url===this._url){
        this.lastError=(e && e.message) || 'seek failed';
        this._fatal(e);
      }
      throw e;
    });
    this._emit('seeked');
    return p;
  }
  _startPoll(){
    if(this._poll) return;
    const seq=this._srcSeq;
    this._poll=setInterval(async()=>{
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
  _stopPoll(){ if(this._poll){ clearInterval(this._poll); this._poll=0; } }
}
NH.NativeAudioEngine=NativeAudioEngine;
})();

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
