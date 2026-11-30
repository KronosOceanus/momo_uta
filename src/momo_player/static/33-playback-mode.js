/* 播放模式：列表/单曲/随机 */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
const songLoopBtn = document.getElementById('songloop');
const ORDER = NH.PLAY_MODE_ORDER, LABEL = NH.PLAY_MODE_LABEL;
function playModeIcon(mode){
  const a = mode === 'one' ? 'transform="translate(-9 -5) scale(.72)"' : '';
  return `<svg class="pm-icon" viewBox="0 0 24 24" aria-hidden="true"><g ${a}><path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/></g>${mode==='one'?'<path d="M11 10h1v4"/>':''}</svg>`;
}
function syncPlayMode(){ if(!songLoopBtn) return; const label=LABEL[NH.playMode]||LABEL.list; songLoopBtn.innerHTML=`<span class="pm-label">${label}</span>${playModeIcon(NH.playMode)}`; songLoopBtn.classList.add('on'); }
let SEQ=0;
function resetShufflePool(uids,current){ const uniq=[...new Set((uids||[]).map(String).filter(Boolean))]; NH.shuffleListKey=uniq.slice().sort().join('\n'); NH.shufflePool=uniq.filter(u=>u!==String(current||'')).sort(()=>Math.random()-0.5); }
function currentPlayUid(){ return NH.PLAYING_UID!==null&&NH.PLAYING_UID!==undefined?String(NH.PLAYING_UID):(NH.S?String(NH.S.uid):''); }
function applyPlayMode(mode){ NH.playMode=mode; if(mode==='shuffle') resetShufflePool(NH.songOrderUids(),currentPlayUid()); else { NH.shufflePool=[]; NH.shuffleListKey=''; } syncPlayMode(); }
function setPlayMode(mode,persist){ if(!ORDER.includes(mode)) mode='list'; const prev=NH.playMode; applyPlayMode(mode); if(persist&&NH.api){ const seq=++SEQ; NH.api('/api/play_mode',{mode}).then(r=>{ if(seq!==SEQ)return; if(r&&r.ok===false){applyPlayMode(prev);NH.done(r.error||'播放模式保存失败');}else if(r&&r.warning)NH.done(r.warning); }).catch(e=>{if(seq!==SEQ)return;applyPlayMode(prev);NH.done('播放模式保存失败：'+e.message);}); } }
function cyclePlayMode(){ setPlayMode(ORDER[(ORDER.indexOf(NH.playMode)+1)%ORDER.length],true); }
function markShufflePlayed(uid){ if(NH.playMode!=='shuffle'||!uid)return; const u=String(uid); NH.shufflePool=(NH.shufflePool||[]).filter(x=>String(x)!==u); }
function takeShuffleUid(uids,current){ const list=[...new Set((uids||[]).map(String).filter(Boolean))]; const key=list.slice().sort().join('\n'); if(key!==NH.shuffleListKey) resetShufflePool(list,current); else NH.shufflePool=(NH.shufflePool||[]).filter(u=>list.includes(String(u))&&String(u)!==String(current||'')); if(!NH.shufflePool.length) resetShufflePool(list,current); return NH.shufflePool.length?NH.shufflePool.shift():(list[0]||null); }
Object.assign(NH, {setPlayMode,cyclePlayMode,syncPlayMode,currentPlayUid,resetShufflePool,markShufflePlayed,takeShuffleUid});
})();
