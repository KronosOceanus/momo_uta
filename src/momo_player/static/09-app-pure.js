/* 应用纯函数：HTML 转义 / 时间格式，无 DOM 状态 */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
function esc(v){
  return String(v == null ? '' : v).replace(/[&<>"']/g, c => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
  }[c]));
}
function fmt(t){ const m=Math.floor(t/60), s=Math.round(t%60); return `${m}:${String(s).padStart(2,'0')}`; }
function creditHtml(credits){ return (credits||[]).map(c=>`<div class="lmeta">${esc(c.text||'')}</div>`).join(''); }
function authHeaders(extra){
  const h = Object.assign({}, extra || {});
  if(NH.TOKEN) h['X-Momo-Token'] = NH.TOKEN;
  return h;
}
function themeColor(name, fallback){
  try{
    const v=getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return v || fallback;
  }catch(e){ return fallback; }
}
Object.assign(NH, {esc, fmt, creditHtml, themeColor, authHeaders});
})();
