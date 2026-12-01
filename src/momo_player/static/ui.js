export function createUi({getToken, toastMs}) {
const toastDuration = toastMs || 4200;
const toastQueue = [];
let toastTimer = null;
let toastBusy = false;
let toastShown = false;
let toastRevision = 0;
let locked = false;

function esc(v){
  return String(v == null ? '' : v).replace(/[&<>"']/g, c => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
  }[c]));
}
function fmt(t){ const m=Math.floor(t/60), s=Math.round(t%60); return `${m}:${String(s).padStart(2,'0')}`; }
function creditHtml(credits){ return (credits||[]).map(c=>`<div class="lmeta">${esc(c.text||'')}</div>`).join(''); }
function authHeaders(extra){
  const h = Object.assign({}, extra || {});
  const token = getToken();
  if(token) h['X-Momo-Token'] = token;
  return h;
}
function themeColor(name, fallback){
  try{
    const v=getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return v || fallback;
  }catch(e){ return fallback; }
}
function toastElement(){
  let t=document.getElementById('toast');
  if(!t){ t=document.createElement('div'); t.id='toast'; document.body.appendChild(t); }
  return t;
}
function showToast(msg, ms){
  const t=toastElement();
  t.textContent=msg;
  t.classList.add('on');
  toastShown=true;
  toastRevision++;
  clearTimeout(toastTimer);
  toastBusy=ms===0;
  if(ms>0) toastTimer=setTimeout(()=>{
    t.classList.remove('on');
    toastShown=false;
    toastBusy=false;
    nextToast();
  }, ms);
}
function nextToast(){
  if(toastBusy || !toastQueue.length) return;
  const [msg, ms]=toastQueue.shift();
  showToast(msg, ms);
}
function toast(msg, ms=toastDuration){
  if(ms===0){ toastQueue.length=0; showToast(msg, 0); return; }
  if(toastBusy || !toastShown){ showToast(msg, ms); return; }
  if(toastQueue.length>=2) toastQueue.shift();
  toastQueue.push([msg, ms]);
}
function clearToast(){
  toastRevision++;
  toastQueue.length=0;
  clearTimeout(toastTimer);
  toastBusy=false;
  toastShown=false;
  const t=document.getElementById('toast'); if(t) t.classList.remove('on');
}
function lock(btn, on){
  locked=on;
  document.querySelectorAll('#rem').forEach(b=>{ if(!b) return;
    b.style.pointerEvents = on ? 'none' : ''; b.style.opacity = on ? '.45' : ''; });
  if(btn) btn.disabled=on;
}
function busy(msg){
  toast(msg, 0);
  const revision = toastRevision;
  return () => { if(revision===toastRevision) clearToast(); };
}
function done(msg){ toast(msg, toastDuration); }
function flash(msg){ toast(msg, 2000); }
function audioSyncStatus(msg){
  const el=document.getElementById('audio-sync-status');
  if(!el) return;
  el.textContent=msg || '';
  el.hidden=!msg;
}

function openDialog(opts){
  return new Promise(resolve => {
    const {id, title, body, input, okText='确定', cancelText='取消', danger=false,
           extraText='', extraValue=null} = opts;
    const back = document.createElement('div');
    back.className = 'dialog-backdrop';
    const box = document.createElement('div');
    box.className = 'dialog';
    box.id = id;
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');

    const h = document.createElement('div');
    h.className = 'dialog-title';
    h.textContent = title;
    box.appendChild(h);

    if(body){
      const p = document.createElement('div');
      p.className = 'dialog-body';
      p.textContent = body;
      box.appendChild(p);
    }

    let inp = null;
    if(input){
      inp = document.createElement('input');
      inp.className = 'dialog-input';
      inp.value = opts.value || '';
      inp.maxLength = opts.maxLength || 200;
      box.appendChild(inp);
    }

    const row = document.createElement('div');
    row.className = 'dialog-actions';
    const cancel = document.createElement('button');
    cancel.type = 'button'; cancel.textContent = cancelText;
    const ok = document.createElement('button');
    ok.type = 'button'; ok.textContent = okText;
    ok.className = 'primary' + (danger ? ' danger' : '');
    row.appendChild(cancel); row.appendChild(ok);
    let extra = null;
    if(extraText){
      extra = document.createElement('button');
      extra.type = 'button'; extra.textContent = extraText;
      row.insertBefore(extra, cancel);
    }
    box.appendChild(row);

    back.appendChild(box);
    back.addEventListener('click', e => {
      if(e.target === back) finish(input ? null : false);
    });
    box.addEventListener('click', e => e.stopPropagation());
    document.body.appendChild(back);

    const finish = v => {
      document.removeEventListener('keydown', key);
      back.remove();
      resolve(v);
    };
    const key = e => {
      if(e.isComposing || e.keyCode === 229) return;
      if(e.key === 'Escape'){ e.preventDefault(); finish(input ? null : false); }
      else if(e.key === 'Enter'){
        e.preventDefault();
        if(input && !inp.value.trim()) return;
        if(!input && extra && document.activeElement === extra){
          finish(extraValue);
          return;
        }
        if(!input && document.activeElement === cancel){ finish(false); return; }
        finish(input ? (inp.value.trim() || null) : true);
      }
    };
    document.addEventListener('keydown', key);

    const submit = () => {
      if(input && !inp.value.trim()) return;
      finish(input ? (inp.value.trim() || null) : true);
    };
    const dismiss = () => finish(input ? null : false);
    ok.onclick = submit;
    cancel.onclick = dismiss;
    if(extra) extra.onclick = () => finish(extraValue);

    if(inp){
      const sync = () => { ok.disabled = !inp.value.trim(); };
      inp.addEventListener('input', sync);
      sync();
      inp.focus(); inp.select();
    }else{
      cancel.focus();
    }
  });
}

function uiPrompt(title, value){
  return openDialog({id:'uiprompt', title, value, input:true});
}

function uiConfirm(title, body, danger){
  return openDialog({id:'uiconfirm', title, body, danger, input:false});
}

function uiLrcConflict(){
  return openDialog({
    id:'lrcconflict',
    title:'服务端歌词已更新',
    body:'重新加载会放弃本地草稿；用本地覆盖会覆盖服务端最新修改。',
    okText:'用本地覆盖',
    cancelText:'取消',
    extraText:'重新加载服务端',
    extraValue:'reload',
    danger:true,
    input:false
  });
}

function inlineEdit(el, cur, opts){
  if(!el || el.querySelector('input')) return;
  const old=el.textContent;
  const inp=document.createElement('input');
  inp.className='numin'; inp.value=opts.fmt(cur);
  el.textContent=''; el.appendChild(inp); inp.focus(); inp.select();
  let closed=false;
  const close=commit=>{
    if(closed) return; closed=true;
    const v=parseFloat(inp.value);
    el.textContent=old;
    if(commit && isFinite(v)) opts.apply(Math.max(opts.min, Math.min(opts.max, v)));
  };
  inp.addEventListener('keydown',e=>{
    e.stopPropagation();
    if(e.key==='Enter'){ e.preventDefault(); close(true); }
    else if(e.key==='Escape'){ close(false); }
  });
  inp.addEventListener('blur',()=>close(false));
}
return {
  esc, fmt, creditHtml, themeColor, authHeaders,
  toast, clearToast, lock, busy, done, flash,
  uiPrompt, uiConfirm, uiLrcConflict, inlineEdit, audioSyncStatus,
  isBusy: () => locked,
  isToastBusy: () => toastBusy,
};
}
