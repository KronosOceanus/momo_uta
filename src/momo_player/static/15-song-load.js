/* 加载层：任务轮询 / 波形请求 */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
const JOB=((window.__CFG||{}).jobs)||{};
async function waitJob(id, onState, opts = {}){
  const timeoutMs = opts.timeoutMs == null ? (JOB.match_timeout_ms || 60000) : opts.timeoutMs;
  const deadline = Date.now() + Math.max(0, timeoutMs);
  for(;;){
    if(opts.isCurrent && !opts.isCurrent()) throw new Error('aborted');
    if(Date.now() >= deadline) throw new Error('timeout');
    const st=await NH.api('/api/jobs/'+id);
    if(onState) onState(st);
    if(st.state==='done' || st.state==='failed' || st.state==='canceled') return st;
    if(Date.now() >= deadline) throw new Error('timeout');
    await new Promise(r=>setTimeout(r, Math.min(JOB.poll_ms||1000,
      Math.max(0, deadline-Date.now()))));
  }
}
async function loadWave(force){
  if(!NH.S) return;
  if(!force && NH.WAVE) return;
  const uid=NH.S.uid, seq=NH.session.begin('wave');
  NH.WAVE=null;
  try{
    const src=(NH.VSTAT && NH.VSTAT.state==='done' && NH.VSTAT.has_vocals) ? '?src=vocals' : '';
    const d=await NH.api('/api/wave/'+encodeURIComponent(uid)+src);
    if(!NH.session.isCurrent('wave',seq) || !NH.S || String(NH.S.uid)!==String(uid)) return;
    if(d.error){ document.getElementById('wavehint').textContent='无法生成波形：'+d.error; return; }
    NH.WAVE=d;
    NH.updateWaveHint();
    NH.drawWave();
  }catch(e){
    if(!NH.session.isCurrent('wave',seq) || !NH.S || String(NH.S.uid)!==String(uid)) return;
    document.getElementById('wavehint').textContent='波形加载失败';
  }
}

function saveOpen(){
  return NH.api('/api/pl',{action:'ui_open', ids:[...NH.OPEN]})
    .catch(err=>NH.reportClientError('ui_open', err.message));
}
Object.assign(NH, {waitJob, loadWave, saveOpen});
})();

/* 歌曲加载：fetch / apply / pending match */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
const JOB=((window.__CFG||{}).jobs)||{};
function syncVocalStatus(d){
  if(!d) return;
  NH.VSTAT = d.vocals || {state:'none'};
  NH.VSTAT_IDX = String(d.uid);
  NH.paintVStatus?.();
}

async function load(ref, autoplay, nextMode){
  if(NH.LRC_REPLACING) return false;
  NH.clearToast();                                   // 换歌前不留下上一首的提示
  const request=NH.session.begin('load');
  NH.viewDispatch({type:'LOAD_START', idx:ref, request});
  NH.syncModes?.();
  const editing=NH.VIEW_MODE==='lrc';
  if(!editing){                                  // 点击后立即切换标题，别等接口
    const it=NH.LIB.find(x=>String(x.uid)===String(ref));
    if(it){
      document.getElementById('vtitle').textContent=it.title+(it.artist?' · '+it.artist:'');
      document.getElementById('lyr').innerHTML='';
      document.getElementById('rmcol').innerHTML='';
    }
  }
  let d;
  try{
    if(editing){
      NH.setLrcLocked(true);
      if(!await NH.flushLrc()) return false;
      if(!NH.session.isCurrent('load',request)) return false;
    }
    d=await NH.api('/api/song/'+encodeURIComponent(ref));
    if(!NH.session.isCurrent('load',request)) return false;
    NH.LRC_VERSION = d.version || 'none';
    NH.syncLyricMark(d.uid, !!(d.lines && d.lines.length) && !d.disabled);
    NH.markShufflePlayed?.(d.uid);
  }catch(e){
    if(NH.session.isCurrent('load',request)){
      NH.viewDispatch({type:'LOAD_FAILED', idx:ref, request, error:e.message});
      NH.syncModes?.();
      NH.done('加载歌曲失败：'+e.message);
    }
    return false;
  }finally{
    if(editing && NH.session.isCurrent('load',request)) NH.setLrcLocked(false);
  }
  if(NH.loop && (NH.PLAYING_UID===null || String(NH.PLAYING_UID)!==String(d.uid))) NH.closeLineLoop?.();
  const changedSong=!NH.S || String(NH.S.uid)!==String(d.uid);
  if(changedSong) NH.session.begin('wave');   // 旧波形请求作废
  if(changedSong){ NH.VSTAT=null; NH.VSTAT_IDX=null; NH.paintVStatus?.(); }
  if(changedSong || nextMode!==undefined){
    NH.VIEW_MODE=nextMode || 'normal';
    NH.syncModes();
  }
  if(d.pending){                               // 没有歌词 → 先能播，再后台匹配
    const knownNoMatch=NH.NO_MATCH.has(String(d.uid));
    NH.viewDispatch({type:'LOAD_PENDING', idx:d.uid, request});
    if(knownNoMatch){
      NH.viewDispatch({type:'LOAD_FAILED', idx:d.uid, request, error:'no lyrics'});
    }else{
      NH.viewDispatch({type:'MATCH_START', idx:d.uid, request});
    }
    NH.syncModes?.();
    NH.S=d; NH.LINES=[]; NH.CREDITS=[]; NH.CUR=-1;
    NH.markViewing?.();
    syncVocalStatus(d);
    NH.syncBackPlaying?.();
    NH.paintTicks?.();
    NH.syncModes?.();   // 已有查看歌曲：开始可用，匹配中其他入口仍禁用
    document.getElementById('vtitle').textContent=d.title+(d.artist?' · '+d.artist:'');
    document.getElementById('rmcol').innerHTML='';
    if(autoplay || NH.PLAYING_UID===null){            // 单击只换 UI，不打断旧音频
      NH.commitAudio();
      if(autoplay) NH.playFromStart?.();
    }
    if(knownNoMatch){                             // 已确认没歌词：不再重跑匹配
      NH.syncModes?.();
      document.getElementById('lyr').innerHTML='';
      return true;
    }
    document.getElementById('lyr').innerHTML='';
    NH.busy('匹配歌词中…');
    let d2=null, jobId=null, matchError=null;
    try{
      const job=await NH.api('/api/jobs',{kind:'match', uid:d.uid});
      jobId=job.id;
      const st=await NH.waitJob(jobId, null, {
        timeoutMs: JOB.match_timeout_ms || 60000,
        isCurrent: () => NH.session.isCurrent('load',request),
      });
      if(!NH.session.isCurrent('load',request)) return false;
      if(st.state==='failed' || st.state==='canceled')
        throw new Error(st.error || (st.state==='canceled' ? '匹配已取消' : '匹配失败'));
      d2=await NH.api('/api/song/'+encodeURIComponent(d.uid));
      if(!NH.session.isCurrent('load',request)) return false;
      if(!d2.pending) return load(d.uid, false, nextMode);   // 只刷新歌词，不重绑/重置音频
    }catch(e){
      if(!NH.session.isCurrent('load',request)) return false;
      matchError=e;
      try{ if(jobId) await NH.api('/api/jobs/'+encodeURIComponent(jobId)+'/cancel',{}); }catch(_){}
    }
    if(!NH.session.isCurrent('load',request)) return false;
    if(matchError){
      const matchStatus = matchError.message==='timeout' ? 'timeout' : 'error';
      NH.viewDispatch({type:'MATCH_FAILED', idx:d.uid, request, error:matchStatus});
      NH.syncModes?.();
      document.getElementById('lyr').innerHTML='';
      NH.done(matchStatus==='timeout' ? '匹配超时，请重试' : '匹配失败，请重试');
      return true;
    }
    const matchStatus = (d2 && d2.match_status) || d.match_status || 'no_match';
    if(matchStatus !== 'network_error') NH.NO_MATCH.add(String(d.uid));
    NH.viewDispatch({type:'MATCH_FAILED', idx:d.uid, request, error:matchStatus});
    NH.syncModes?.();
    document.getElementById('lyr').innerHTML='';
    const msg = matchStatus==='network_error' ? '网络请求失败，暂未匹配到歌词'
      : matchStatus==='no_lyrics' ? '找到了候选，但没有可用歌词'
      : '这首歌没匹配到歌词，仍可播放';
    NH.done(msg);
    return true;
  }
  {
    NH.viewDispatch({type:'LOAD_READY', idx:d.uid, request});
    NH.NO_MATCH.delete(String(d.uid));
    NH.S=d; NH.LINES=d.lines; NH.CREDITS=d.credits||[]; NH.CUR=-1;
    NH.markViewing?.();
    NH.syncBackPlaying?.();
    NH.paintTicks?.();
    if(String(NH.PLAYING_UID) !== String(d.uid)){
      document.querySelectorAll('.ln.on,.ln2.on').forEach(el=>el.classList.remove('on'));
    }
    document.getElementById('vtitle').textContent=d.title+(d.artist?' · '+d.artist:'');
    document.getElementById('lyr').innerHTML=NH.creditHtml(NH.CREDITS)+NH.LINES.map((l,n)=>{
      const tr=l.trans ? `<div class="lntrans">${String(l.trans).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')}</div>` : '';
      return `<div class="ln" data-n="${n}" data-lid="${l.lid||''}"><span class="tx">${String(n+1).padStart(2,'0')}</span> ${l.ruby}${tr}</div>`;
    }).join('');
    document.querySelectorAll('.ln').forEach(el=>{
      const n=+el.dataset.n;
      el.onclick=e=>{ if(e.detail>1) return; NH.selectLine(n); };
      el.ondblclick=()=>NH.playLine(n);
    });
    NH.renderSide();
    NH.OFFSET = d.offset || 0;
    document.getElementById('offval').textContent = NH.OFFSET.toFixed(2)+'s';
    NH.syncModes();
    NH.paintTicks?.();
    if(NH.VIEW_MODE==='lrc') NH.renderLrcTable();
    else NH.WAVE=null;
    if(NH.PLAYING_UID===null) NH.commitAudio();                 // 第一次载入才绑定音频

    if(autoplay){ NH.commitAudio(); NH.playFromStart?.(); }
  }
  syncVocalStatus(d);
  if(NH.VIEW_MODE!=='lrc') NH.WAVE=null;
  return true;
}


Object.assign(NH, {load});
})();
