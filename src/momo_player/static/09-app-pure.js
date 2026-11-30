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
Object.assign(NH, {esc, fmt});
})();
