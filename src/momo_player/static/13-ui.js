/* UI owner：toast / busy / lock */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
const UI=((window.__CFG||{}).player||{}).ui || {};
function _toastEl(){
  let t=document.getElementById('toast');
  if(!t){ t=document.createElement('div'); t.id='toast'; document.body.appendChild(t); }
  return t;
}
function _showToast(msg, ms){
  const t=_toastEl();
  t.textContent=msg; t.classList.add('on'); NH.TOAST_SHOWN=true;
  clearTimeout(NH.TOAST_T);
  NH.TOAST_BUSY = ms===0;
  if(ms>0) NH.TOAST_T=setTimeout(()=>{
    t.classList.remove('on'); NH.TOAST_SHOWN=false; NH.TOAST_BUSY=false; _nextToast();
  }, ms);
}
function _nextToast(){
  if(NH.TOAST_BUSY || !NH.TOAST_Q.length) return;
  const [msg, ms]=NH.TOAST_Q.shift(); _showToast(msg, ms);
}
function toast(msg, ms=(UI.toast_ms||4200)){
  if(ms===0){ NH.TOAST_Q=[]; _showToast(msg, 0); return; }
  if(NH.TOAST_BUSY){ _showToast(msg, ms); return; }
  if(!NH.TOAST_SHOWN){ _showToast(msg, ms); return; }
  if(NH.TOAST_Q.length>=2) NH.TOAST_Q.shift();
  NH.TOAST_Q.push([msg, ms]);
}
function clearToast(){
  NH.TOAST_Q=[]; clearTimeout(NH.TOAST_T); NH.TOAST_BUSY=false; NH.TOAST_SHOWN=false;
  const t=document.getElementById('toast'); if(t) t.classList.remove('on');
}
function lock(btn, on){
  NH.BUSY=on;
  document.querySelectorAll('#rem').forEach(b=>{ if(!b) return;
    b.style.pointerEvents = on ? 'none' : ''; b.style.opacity = on ? '.45' : ''; });
  if(btn) btn.disabled=on;
}
function busy(msg){ toast(msg, 0); }
function done(msg){ toast(msg, UI.toast_ms||4200); }
function flash(msg){ toast(msg, 2000); }
Object.assign(NH, {_toastEl, _showToast, _nextToast, toast, clearToast, lock, busy, done, flash});
})();
