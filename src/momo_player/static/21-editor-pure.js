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

const META_TAG_RE=/^\[(ar|al|ti|au|by|offset|length|re|ve|la|id|tool):/i;
const META_CREDIT_RE=/^(?:作詞|作词|作曲|編曲|编曲|訳詞|訳词|制作|製作|演唱|歌|Lyrics|Composer|Arranger|Producer|Composed|Produced)\s*(?:by\s*)?[:：]/i;
function newLid(){
  const bytes = new Uint8Array(4);
  if(window.crypto && window.crypto.getRandomValues) window.crypto.getRandomValues(bytes);
  else for(let i=0;i<bytes.length;i++) bytes[i]=Math.floor(Math.random()*256);
  return 'l_'+Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
}
function newRowId(){
  const bytes=new Uint8Array(4);
  if(window.crypto && window.crypto.getRandomValues) window.crypto.getRandomValues(bytes);
  else for(let i=0;i<bytes.length;i++) bytes[i]=Math.floor(Math.random()*256);
  return 'r_'+Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
}
function rowKind(text){
  const t=(text||'').trim();
  if(!t) return 'blank';
  if(META_TAG_RE.test(t) || META_CREDIT_RE.test(t)) return 'metadata';
  return 'lyric';
}
function sliceTokens(row, start, end, shift=0){
  return (row.tokens||[]).filter(t=>t.start>=start && t.end<=end)
    .map(t=>({...t, start:t.start+shift, end:t.end+shift}));
}

function ensureLid(row){
  if(!row.lid) row.lid=newLid();
  return row.lid;
}
function splitRow(row, pos){
  const text=row.text||'';
  const left=text.slice(0,pos), right=text.slice(pos);
  const leftTokens=sliceTokens(row,0,pos);
  const rightTokens=sliceTokens(row,pos,text.length,-pos);
  ensureLid(row);
  const oldLid=row.lid, oldT=row.t, oldTrans=row.trans||'';
  const leftEmpty=!left.trim(), rightEmpty=!right.trim();
  let rightLid=newLid(), rightT=null, rightTrans='';
  if(leftEmpty && !rightEmpty){
    row.lid=newLid(); row.t=null; row.trans='';
    rightLid=oldLid; rightT=oldT; rightTrans=oldTrans;
  }
  row.text=left; row.tokens=leftTokens; row.kind=rowKind(left);
  return {id:newRowId(), kind:rowKind(right), t:rightT, text:right,
          trans:rightTrans, lid:rightLid, tokens:rightTokens};
}
function mergeRows(prev, cur){
  const prevText=prev.text||'', curText=cur.text||'';
  const useCurLid=!prevText.trim() && curText.trim() && cur.lid;
  const lid=useCurLid ? cur.lid : ensureLid(prev);
  const offset=prevText.length;
  prev.text=prevText+curText;
  prev.kind=rowKind(prev.text);
  if(prev.t==null && cur.t!=null) prev.t=cur.t;
  prev.lid=lid;
  prev.tokens=[...(prev.tokens||[]), ...(cur.tokens||[]).map(t=>({
    ...t, start:t.start+offset, end:t.end+offset
  }))];
}

function editorRowIndex(line, rows){
  if(!line || !Array.isArray(rows) || !rows.length) return 0;
  if(line.lid){
    const byLid=rows.findIndex(r=>r && r.lid===line.lid);
    if(byLid>=0) return byLid;
  }
  if(line.t!==null && line.t!==undefined){
    let best=-1, dist=Infinity;
    rows.forEach((r,i)=>{
      if(!r || r.t===null || r.t===undefined) return;
      const d=Math.abs(+r.t - +line.t);
      if(d<dist){ dist=d; best=i; }
    });
    if(best>=0) return best;
  }
  return 0;
}

function timeFitsRow(i, t){
  if(t===null || t===undefined) return true;
  let prev=null, next=null;
  for(let k=i-1;k>=0;k--){ if(NH.EROWS[k] && NH.EROWS[k].t!=null){ prev=NH.EROWS[k].t; break; } }
  for(let k=i+1;k<NH.EROWS.length;k++){ if(NH.EROWS[k] && NH.EROWS[k].t!=null){ next=NH.EROWS[k].t; break; } }
  return (prev===null || prev<=t) && (next===null || t<=next);
}
function timeFitsInsert(at, rows){
  let prev=null, next=null;
  for(let k=at-1;k>=0;k--){ if(NH.EROWS[k] && NH.EROWS[k].t!=null){ prev=NH.EROWS[k].t; break; } }
  for(let k=at;k<NH.EROWS.length;k++){ if(NH.EROWS[k] && NH.EROWS[k].t!=null){ next=NH.EROWS[k].t; break; } }
  const timed=(rows||[]).map(r=>r.t).filter(t=>t!=null).sort((a,b)=>a-b);
  if(timed.length && ((prev!=null && timed[0]<prev) || (next!=null && timed[timed.length-1]>next))) return false;
  return true;
}

function rowHtml(r,i){
  return `<div class="lerow${i===NH.ESEL?' sel':''}${NH.SEL.has(i)?' picked':''}" data-i="${i}">
    <span class="no">${String(i+1).padStart(2,'0')}</span>
    <input class="ts${r.t===null?' none':''}" data-i="${i}" value="${r.t===null?'':lrcFmt(r.t)}" placeholder="mm:ss.xx">
    <span class="bind" data-i="${i}" title="把标记时间写进这一行">↤</span>
    <input class="tx" data-i="${i}" value="${(r.text||'').replace(/&/g,'&amp;').replace(/"/g,'&quot;')}">
    ${NH.TRANS_EDIT?`<input class="tx trans" data-i="${i}" value="${(r.trans||'').replace(/&/g,'&amp;').replace(/"/g,'&quot;')}">`:''}
    <span class="del" data-i="${i}" title="删除这一行">✕</span>
  </div>`;
}
function lrcText(){
  return NH.EROWS.map(r=>{
    const stamp=lrcFmt(r.t);
    return `${stamp ? `[${stamp}]` : ''}${r.text||''}`;
  }).join('\n')+'\n';
}

function mergeSavedIds(ids){
  if(!Array.isArray(ids)) return;
  for(const item of ids){
    const i=+item.i, row=NH.EROWS[i];
    if(!row || (row.text||'')!==(item.text||'')) continue;
    if(item.lid) row.lid=item.lid;
    if(Array.isArray(item.tokens)) row.tokens=item.tokens;
  }
}
function lrcPayload(){
  return NH.EROWS.map(x=>{
    const row={id:x.id||newRowId(), kind:x.kind||rowKind(x.text), t:x.t, text:x.text||'',
               trans:x.trans||''};
    if(x.lid) row.lid=x.lid;
    if(Array.isArray(x.tokens) && x.tokens.length) row.tokens=x.tokens.map(t=>({...t}));
    return row;
  });
}

function renderSide(){
  const col=document.getElementById('rmcol');
  col.innerHTML=NH.LINES.map((l,n)=>`<div class="ln2" data-n="${n}">
    <span class="tx">${String(n+1).padStart(2,'0')}</span>${(NH.MODE==='rm'?(l.rmH||l.rm):(l.kyH||l.ky))||''}</div>`).join('');
  col.querySelectorAll('.ln2').forEach(el=>{
    const n=+el.dataset.n;
    el.onclick=e=>{ if(e.detail>1) return; NH.selectLine(n); };
    el.ondblclick=()=>NH.playLine(n);
  });
  if(NH.CUR>=0) paint2(NH.CUR);
}
function paint2(n){
  const meta = !NH.LINES[n] || NH.isMetaLine(NH.LINES[n]);
  document.querySelectorAll('.ln2').forEach((el,i)=>el.classList.toggle('on', i===n && !meta));
  if(meta) return;
  const el2=document.querySelectorAll('.ln2')[n];
  if(el2)el2.scrollIntoView({block:'center'});
}
Object.assign(NH, {renderSide, paint2, mergeSavedIds, lrcPayload, lrcText, rowHtml, lrcFmt, timeFitsRow, timeFitsInsert, lrcParse, newLid, newRowId, rowKind, sliceTokens, ensureLid, splitRow, mergeRows, editorRowIndex});
})();
