export function createApi({authHeaders, viewPhase = () => 'idle', viewMode = () => 'normal', viewedIndex = () => null, audioKind = () => 'none'}) {
const _ERR_SEEN = new Map();
const SLOW_MS=300;
function perfNow(){
  return (typeof performance!=='undefined' && performance.now)
    ? performance.now() : Date.now();
}
function reportClientError(kind, message, stack, extra){
  try{
    const msg=String(message||'unknown').slice(0,500);
    const key=kind+'|'+msg;
    const now=Date.now();
    if(_ERR_SEEN.get(key) && now-_ERR_SEEN.get(key)<10000) return;
    _ERR_SEEN.set(key, now);
    if(_ERR_SEEN.size>50){
      for(const [k,t] of _ERR_SEEN) if(now-t>60000) _ERR_SEEN.delete(k);
    }
    const ctx=Object.assign({
      phase: viewPhase(), mode:viewMode(), idx:viewedIndex(),
      page:(typeof location!=='undefined' ? location.pathname : '')
    }, extra||{});
    fetch('/api/log',{method:'POST',headers:authHeaders({'Content-Type':'application/json'}),
      body:JSON.stringify({kind,message:msg,stack:String(stack||'').slice(0,4000),context:ctx})
    }).catch(()=>{});
  }catch(e){}
}
function logSlowApi(path, status, started){
  try{
    const ms=Math.round(perfNow()-started);
    if(ms<SLOW_MS) return;
    reportClientError('api_slow', `${path} ${status||''} ${ms}ms`, '', {
      path:String(path).slice(0,200), status, ms,
      visibility:(typeof document!=='undefined' && document.visibilityState) || '',
      hidden:!!(typeof document!=='undefined' && document.hidden), state:audioKind()
    });
  }catch(e){}
}
async function api(path, body, requestOpts = {}){
  const headers=authHeaders(body ? {'Content-Type':'application/json'} : {});
  const opts=body ? {method:'POST',headers,body:JSON.stringify(body), signal:requestOpts.signal}
                   : (Object.keys(headers).length || requestOpts.signal ? {headers, signal:requestOpts.signal} : undefined);
  const started=perfNow();
  let r;
  try{ r=await fetch(path,opts); }
  catch(e){ if(!requestOpts.signal?.aborted) logSlowApi(path,0,started); throw e; }
  if(!r.ok){
    let d=null;
    try{ d=await r.clone().json(); }catch(e){}
    if(r.status===409 && d && d.ok===false){ logSlowApi(path,r.status,started); return d; }
    let msg=(d && (d.error||d.detail||d.message)) || ('HTTP '+r.status);
    if(!d){ try{ const t=await r.text(); if(t) msg=t.length>200?t.slice(0,200):t; }catch(e2){} }
    logSlowApi(path,r.status,started);
    const err=new Error(msg); if(d && d.error_code) err.code=d.error_code; throw err;
  }
  const data=await r.json(); logSlowApi(path,r.status,started); return data;
}
if(typeof setInterval==='function'){
  let last=perfNow();
  setInterval(()=>{
    const t=perfNow(), lag=t-last-500; last=t;
    if(!(typeof document!=='undefined' && document.hidden) && lag>=SLOW_MS)
      reportClientError('loop_lag',`lag=${Math.round(lag)}ms`,'',{lag:Math.round(lag),
        visibility:typeof document !== 'undefined' ? document.visibilityState : '',state:audioKind()});
  },500);
}
if(typeof document!=='undefined' && document.addEventListener && typeof requestAnimationFrame==='function'){
  document.addEventListener('pointerdown',e=>{
    const t=perfNow();
    requestAnimationFrame(()=>{
      const ms=Math.round(perfNow()-t);
      if(!document.hidden && ms>=SLOW_MS) reportClientError('input_lag',`pointerdown ${ms}ms`,'',{
        ms,target:(e.target && e.target.id)||(e.target && e.target.className)||'',
        visibility:document.visibilityState,state:audioKind()});
    });
  },true);
}
return Object.freeze({api,reportClientError});
}
