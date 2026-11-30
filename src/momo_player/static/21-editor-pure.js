/* LRC 编辑器纯函数：时间格式化/解析，无 DOM 状态 */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
function lrcFmt(t){
  if(t===null || t===undefined) return '';
  const m=Math.floor(t/60), s=t-m*60;
  return `${String(m).padStart(2,'0')}:${s.toFixed(2).padStart(5,'0')}`;
}
function lrcParse(v){
  const m=/^(\d+):(\d+(?:\.\d+)?)$/.exec((v||'').trim());
  if(!m) return null;
  return Math.round((+m[1]*60 + +m[2])*100)/100;
}
Object.assign(NH, {lrcFmt, lrcParse});
})();
