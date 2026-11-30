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
