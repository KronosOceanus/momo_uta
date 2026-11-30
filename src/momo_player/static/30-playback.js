/* 播放纯函数：速度档位与标签 */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
const SPEED_VALUES = [1.25, 1.2, 1.1, 1.0, 0.9, 0.8, 0.7, 0.6, 0.5];
function normalizeSpeed(speed){
  speed = Math.max(0.5, Math.min(1.25, +speed || 1));
  return SPEED_VALUES.reduce((best, v) =>
    Math.abs(v - speed) < Math.abs(best - speed) ? v : best, SPEED_VALUES[0]);
}
function speedLabel(speed){
  const text=(+speed || 1).toFixed(2).replace(/0$/, '');
  return text + '×';
}
function keyLabel(key){
  return key ? (key > 0 ? '+' + key : String(key)) : '原调';
}
const PLAY_MODE_ORDER = ['list', 'one', 'shuffle'];
const PLAY_MODE_LABEL = {list: '列表循环', one: '单曲循环', shuffle: '随机播放'};
Object.assign(NH, {SPEED_VALUES, normalizeSpeed, speedLabel, keyLabel, PLAY_MODE_ORDER, PLAY_MODE_LABEL});
})();

/* 命名空间模块：唯一全局是 window.NH */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
let txBusy = false;
let txToken = 0;
let txWantSpeed = null;
let txWantKey = null;
const KEY_MIN = -6, KEY_MAX = 6;
const SPEED_VALUES = NH.SPEED_VALUES, normalizeSpeed = NH.normalizeSpeed, speedLabel = NH.speedLabel, keyLabel = NH.keyLabel;
const CFG=(window.__CFG)||{};
const UI=(CFG.player&&CFG.player.ui)||{};
const PL=CFG.player||{};
const TOGGLE_DEBOUNCE_MS = 320;
// 播放器 · 统一播放层与播放条
function markPlaying(){
  document.querySelectorAll('.it').forEach(x=>{
    x.dataset.playing = (String(x.dataset.u)===String(NH.PLAYING_UID)) ? '1' : ''; });
}
function markViewing(){
  const u=NH.S && NH.S.uid;
  document.querySelectorAll('.it').forEach(x=>{
    x.dataset.viewing = (u!==null && u!==undefined && String(x.dataset.u)===String(u)) ? '1' : ''; });
}
function syncPlayControls(){
  const on = NH.PLAYING_UID !== null && NH.PLAYING_UID !== undefined;
  ['prev','next','loop','play2','back10','fwd10'].forEach(id=>{
    const el=document.getElementById(id); if(el) el.disabled=!on;
  });
  const seek=document.getElementById('seek'); if(seek) seek.classList.toggle('off', !on);
}
function syncLoopBtn(){
  const b=document.getElementById('loop'); if(!b) return;
  b.textContent = '单句循环：' + (NH.loop ? '开' : '关');
  b.classList.toggle('on', NH.loop);
}
function syncNativeLoop(){
  if(!NH.au || !NH.au.isNative || !NH.playback) return;
  if(!NH.loop){ NH.playback.clearLoop?.().catch(()=>{}); return; }
  const items=navItems();
  const at=items.findIndex(x=>x.i===NH.LOOP_ROW);
  if(at<0) return;
  const start=items[at].t;
  const end=(at+1<items.length) ? items[at+1].t : start+8;
  NH.playback.setLoop(start, Math.min(end, NH.au.duration || end),
                      NH.playback.currentSongTime()).catch(e=>{
    NH.reportClientError?.('native_loop', e.message, '', {start, end});
  });
}
function closeLineLoop(){
  if(!NH.loop) return;
  NH.loop=false; NH.LOOP_ROW=-1; syncLoopBtn(); syncNativeLoop();
}
NH.closeLineLoop = closeLineLoop;

function findSongItem(uid){
  const u=String(uid);
  for(const g of (NH.PLS||[])){
    for(const it of (g.items||[])){
      if(String(it.uid)===u) return it;
    }
  }
  for(const it of (NH.LIB||[])){
    if(String(it.uid)===u) return it;
  }
  return null;
}

function commitAudio(song){
  song = song || NH.S;
  if(!song) return;
  const prev=NH.PLAYING_UID;
  if(prev!==null && prev!==undefined && String(prev)!==String(song.uid)) closeLineLoop();
  NH.session.begin('seek'); NH.session.begin('lineplay');
  const switched = prev !== null && prev !== undefined
    && String(prev) !== String(song.uid);
  if(switched) resetSpeedTo1();
  NH.PLAYING_UID = song.uid;
  NH.PLAY_ITEM = song;
  setTransformBusy(txBusy);
  markPlaying();
  NH.au.src = song.audio || ('/audio/'+encodeURIComponent(song.uid));
  NH.au.preload().catch(()=>{});
  NH.paintTicks?.();
  document.getElementById('ttl').textContent = '▶ ' + song.title + (song.artist?' · '+song.artist:'');
  syncPlayBtn(); syncPlayControls();
  syncBackPlaying();
}

function playTarget(uid){
  const item = findSongItem(uid);
  if(!item){
    NH.done?.('歌曲不可用');
    return false;
  }
  commitAudio(item);
  playFromStart(item);
  return true;
}

function syncBackPlaying(){
  const b=document.getElementById('backplaying');
  if(!b) return;
  const diff = NH.PLAYING_UID !== null && NH.PLAYING_UID !== undefined
    && NH.PLAY_ITEM && NH.S
    && String(NH.PLAYING_UID) !== String(NH.S.uid);
  b.hidden = !diff;
}

// ── 统一播放层
// ── 统一播放层：普通视图与编辑表格共用同一套时间语义 ──
const META_RE=/^(?:作詞|作词|作曲|編曲|编曲|訳詞|訳词|制作|製作|演唱|歌|Lyrics|Composer|Arranger|Producer|Composed|Produced)\s*(?:by\s*)?[:：]/i;
function viewLines(){ return NH.VIEW_MODE==='lrc' ? NH.EROWS : NH.LINES; }
function lineT(l){ return (l && l.t!==null && l.t!==undefined) ? l.t+NH.OFFSET : null; }
function isMetaLine(l){
  return !l || l.kind==='metadata' || l.meta || META_RE.test((l.text||'').trim());
}
function idxAt(t){
  const ls=viewLines(); let n=-1;
  for(let i=0;i<ls.length;i++){
    const tt=lineT(ls[i]);
    // meta 行不参与播放高亮；否则播放到 meta 区间时
    // 每帧都 highlight 它，会把用户滚动拉回开头。
    if(tt!==null && !isMetaLine(ls[i]) && tt<=t) n=i;
  }
  return n;
}
function navItems(){
  return viewLines().map((l,i)=>({i, t:lineT(l)})).filter(x=>x.t!==null && !isMetaLine(viewLines()[x.i]));
}
// ── 精确定位：旧声音立刻停 → 定位 → 能出声了再继续播 ──
function seekIdx(i){
  const ls=viewLines(); const l=ls[i];
  if(!l || isMetaLine(l) || lineT(l)===null) return;
  if(NH.PLAYING_UID!==NH.S.uid) commitAudio();
  const t=Math.max(0, lineT(l));
  NH.playback.seekSong(t);                                  // 统一按 songTime 定位
  highlight(i);
  if(NH.loop && !isMetaLine(viewLines()[i])){ NH.LOOP_ROW=i; syncNativeLoop(); }
  if(NH.VIEW_MODE==='lrc'){ NH.ESEL=i; NH.SEL.clear(); NH.paintSelection(); }
}
function selectLine(i){
  const ls=viewLines(); const l=ls[i];
  if(!l || isMetaLine(l) || lineT(l)===null) return;
  if(NH.S && String(NH.PLAYING_UID) === String(NH.S.uid)){
    seekIdx(i);                         // 正在播这首：跳转，保持播放/暂停状态
  }else{
    NH.WMARK[NH.S.uid]=lineT(l);        // 查看另一首：只移动波形头
    highlight(i);                       // 只高亮，不碰音频
  }
}

async function playLine(i){
  if(!NH.S) return;
  const ls=viewLines(); const l=ls[i];
  if(!l || isMetaLine(l) || lineT(l)===null) return;
  const song = NH.S;
  NH.WMARK[song.uid]=lineT(l);
  if(String(NH.PLAYING_UID)!==String(song.uid)) NH.commitAudio();
  const seq=NH.session.begin('lineplay');
  const ok=await NH.playback.seekSong(Math.max(0, lineT(l)));
  if(!ok || !NH.session.isCurrent('lineplay', seq) || NH.S !== song) return;
  await NH.playback.play().catch(()=>{});
  if(!NH.session.isCurrent('lineplay', seq) || NH.S !== song) return;
  highlight(i);
}

function nextIdx(dir){
  const items=navItems(); if(!items.length) return null;
  const i=idxAt(NH.playback.currentSongTime());
  const at=items.findIndex(x=>x.i===i);
  if(at<0) return items[0].i;              // 开头之前：上一句/下一句都停在第一句
  if(dir>0) return items[Math.min(at+1, items.length-1)].i;
  return items[Math.max(at-1, 0)].i;
}
function highlight(i){
  const ls=viewLines(); const l=ls[i];
  NH.CUR=i;
  if(NH.VIEW_MODE==='lrc'){
    document.querySelectorAll('.lerow').forEach(el=>
      el.classList.toggle('cur', +el.dataset.i===i));
    // 播放中不自动滚动表格：换行时滚动正是"画面顿一下"的可疑来源
    if(!NH.SEL.size && NH.au.paused)
      document.querySelector(`.lerow[data-i="${i}"]`)?.scrollIntoView({block:'nearest'});
  }else{
    document.querySelectorAll('.ln').forEach((el,k)=>el.classList.toggle('on', k===i && !isMetaLine(ls[k])));
    if(!isMetaLine(ls[i]))
      document.querySelectorAll('.ln')[i]?.scrollIntoView({block:'center'});
  }
  // 播放时 rAF 循环已在画波形，这里不再重复画
  // 右侧罗马音：编辑模式下按行号对齐（编辑后的文本与右侧同源），普通模式按时间
  if(NH.VIEW_MODE==='lrc'){
    // 右侧罗马音在编辑模式下隐藏，不需要联动
  }else{
    NH.paint2(i);          // 右侧只跟随"当前行"；meta 区间两边都不亮
  }
}


// ── 自绘播放条 ────────────────────────────────
function fmtTime(t){
  if(!isFinite(t)||t<0) t=0;
  const m=Math.floor(t/60), s=Math.floor(t%60);
  return `${m}:${String(s).padStart(2,'0')}`;
}
function paintTransport(){
  const snap=NH.playback.snapshot();
  const dur=snap.duration;
  const cur=snap.songTime;
  document.getElementById('tcur').textContent=fmtTime(cur);
  document.getElementById('tdur').textContent=fmtTime(dur);
  const pct=dur?Math.min(100, cur/dur*100):0;
  document.getElementById('fill').style.width=pct+'%';
  document.getElementById('thumb').style.left=pct+'%';
  document.getElementById('play2ico').textContent = NH.au.paused ? '▶' : '⏸';
  document.getElementById('mute').textContent = NH.au.muted||NH.au.volume===0 ? '🔇' : '🔊';
}
function paintTicks(){
  const box=document.getElementById('ticks'); box.innerHTML='';
  // 只有正在查看的歌就是正在播放的歌，竖线才有意义。
  if(!NH.S || NH.PLAYING_UID===null || NH.PLAYING_UID===undefined
     || String(NH.PLAYING_UID)!==String(NH.S.uid)) return;
  const dur=NH.playback.duration(); if(!dur) return;
  // LRC 模式下 EROWS 才是正在编辑的歌词；普通模式读播放行。
  const rows=NH.VIEW_MODE==='lrc' ? (NH.EROWS||[]) : (NH.LINES||[]);
  const frag=document.createDocumentFragment();
  rows.forEach(l=>{
    const at=lineT(l);
    if(at===null) return;
    const i=document.createElement('i');
    const pct=at/dur*100;
    i.style.left=Math.max(0, Math.min(100, pct))+'%';
    frag.appendChild(i);
  });
  box.appendChild(frag);
}
function seekToClientX(x){
  if(NH.PLAYING_UID===null) return;
  const r=document.getElementById('seek').getBoundingClientRect();
  const ratio=Math.max(0,Math.min(1,(x-r.left)/r.width));
  const dur=NH.playback.duration();
  if(dur) NH.playback.seekSong(ratio*dur);
  paintTransport();
}
NH.playback = NH.playback || {};
NH.playback.init = () => {
  const run = (name, fn) => { try { fn(); } catch(e) {
    NH.__bootError = 'playback.' + name + ': ' + (e && e.message || e);
    console.error('[playback init]', name, e);
    try { NH.reportClientError?.('nh_boot', NH.__bootError, e && e.stack || ''); } catch(_) {} 
  } };
  run('state', initPlaybackState);
  run('transport', () => NH.transport?.bindTransport?.());
  run('rate', () => NH.transport?.initRate?.());
  run('mediaKeys', () => NH.transport?.initMediaKeys?.());
  run('mode', () => { if(songLoopBtn) songLoopBtn.onclick = () => NH.cyclePlayMode?.(); NH.syncPlayMode?.(); });
  run('events', () => NH.playback.bindEvents?.());
};
let TOGGLE_AT=0;
function togglePlayPause(){
  const now=performance.now();
  if(now-TOGGLE_AT<TOGGLE_DEBOUNCE_MS) return;              // 防止 pointerdown + click 连发
  TOGGLE_AT=now;
  if(NH.PLAYING_UID===null || NH.PLAYING_UID===undefined){
    // 底部播放按钮 / 空格 / 全局媒体键：没有播放源时从当前查看歌曲开始。
    if(NH.S){ commitAudio(); playFromStart(); }
    return;
  }
  NH.playback.toggle();
}
function syncPlayBtn(){ const ico=document.getElementById('play2ico'); if(ico) ico.textContent = NH.au.paused ? '▶' : '⏸'; }
function playFromStart(song){
  song = song || NH.S;
  if(!song) return;
  const uid = song.uid;
  NH.au.preload().then(() => {
    if(!NH.PLAY_ITEM || String(NH.PLAY_ITEM.uid)!==String(uid)
       || String(NH.PLAYING_UID)!==String(uid)) return;
    NH.playback.seekSong(0).then(()=>NH.playback.play()).catch(()=>{});
  }).catch(()=>{});
}
NH.playFromStart = playFromStart;

function playingSong(){
  if(NH.PLAYING_UID===null || NH.PLAYING_UID===undefined) return null;
  if(NH.PLAY_ITEM && String(NH.PLAY_ITEM.uid)===String(NH.PLAYING_UID)) return NH.PLAY_ITEM;
  return findSongItem(NH.PLAYING_UID);
}
function speedTarget(){
  return playingSong();
}
function resetSpeedTo1(){
  setSpeedUI(1, false);
  const resetRate=document.getElementById('rate');
  if(resetRate) resetRate.value='1';
  NH.RATE=1; NH.KEY=0;
  setKeyUI(0, false);
  if(NH.playback) NH.playback.setTransform(1, 0).catch(()=>{});
}
function currentTransformSpeed(){
  const el=document.getElementById('rate');
  return normalizeSpeed(+(el && el.value) || 1);
}
function setSpeedUI(speed, busy){
  speed = normalizeSpeed(speed);
  const rate=document.getElementById('rate');
  if(rate) rate.value=speed.toFixed(2);
  const rv=document.getElementById('rv');
  if(rv) rv.textContent=speedLabel(speed);
  const sp=document.getElementById('speedpick');
  if(sp) sp.textContent=speedLabel(speed);
  if(sp) sp.disabled=!!busy || !speedTarget();
}
function setKeyUI(key, busy){
  key = Math.max(KEY_MIN, Math.min(KEY_MAX, parseInt(key, 10) || 0));
  NH.KEY = key;
  const kp=document.getElementById('keypick');
  if(kp) kp.textContent=keyLabel(key);
  if(kp) kp.disabled=!!busy || !speedTarget();
}
function setTransformBusy(busy){
  if(busy) closeValueMenu();
  const rate=document.getElementById('rate');
  if(rate) rate.disabled=!!busy;
  setKeyUI(NH.KEY || 0, !!busy);
  const sp=document.getElementById('speedpick');
  if(sp){ sp.textContent=speedLabel(currentTransformSpeed());
    sp.disabled=!!busy || !speedTarget(); }
}

let valueMenu = null;
function closeValueMenu(){
  if(valueMenu){ valueMenu.remove(); valueMenu=null; }
}
function openValueMenu(anchor, values, current, pick, label){
  closeValueMenu();
  if(!anchor || anchor.disabled) return;
  const menu=document.createElement('div');
  menu.className='valmenu';
  let selected=null;
  values.forEach(v=>{
    const b=document.createElement('button');
    b.type='button';
    b.textContent=label(v);
    if(String(v)===String(current)){ b.classList.add('on'); selected=b; }
    b.onclick=ev=>{
      ev.stopPropagation();
      closeValueMenu();
      pick(v);
    };
    menu.appendChild(b);
  });
  document.body.appendChild(menu);
  valueMenu=menu;
  const r=anchor.getBoundingClientRect();
  const w=r.width;
  const h=menu.offsetHeight || 220;
  menu.style.width=Math.round(w)+'px';
  let top=r.top-h-6;
  if(top<8) top=Math.min(innerHeight-h-8, r.bottom+6);
  let left=Math.min(r.left, innerWidth-w-8);
  left=Math.max(8, left);
  menu.style.left=left+'px';
  menu.style.top=Math.max(8, top)+'px';
  // 当前项垂直居中；列表顶部/底部自然贴边。
  if(selected){
    const offset=selected.offsetTop - (menu.clientHeight - selected.offsetHeight) / 2;
    menu.scrollTop=Math.max(0, Math.min(menu.scrollHeight - menu.clientHeight, offset));
  }
}
function openKeyPicker(){
  if(txBusy) return;
  openValueMenu(document.getElementById('keypick'),
    [6,5,4,3,2,1,0,-1,-2,-3,-4,-5,-6], NH.KEY || 0,
    v=>applyKey(v), keyLabel);
}
function openSpeedPicker(){
  if(txBusy) return;
  openValueMenu(document.getElementById('speedpick'),
    SPEED_VALUES, currentTransformSpeed(),
    v=>{ setSpeedUI(v, false); applySpeed(v); }, v=>speedLabel(v));
}


async function applyTransform(speed, key){
  speed = normalizeSpeed(speed);
  key = Math.max(KEY_MIN, Math.min(KEY_MAX, parseInt(key, 10) || 0));
  if(txBusy){ txWantSpeed=speed; txWantKey=key; return; }
  const target=speedTarget();
  if(!target){ setKeyUI(key, false); setSpeedUI(speed, false); return; }
  const token=++txToken;
  const prevSpeed=+NH.RATE || 1;
  const prevKey=NH.KEY || 0;
  txBusy=true;
  setTransformBusy(true);
  try{
    if(!NH.playback || typeof NH.playback.setTransform!=='function')
      throw new Error('原生变速不可用');
    await NH.playback.setTransform(speed, key);
    if(token!==txToken) return;
    NH.RATE=speed; NH.KEY=key;
    setSpeedUI(speed, false);
    setKeyUI(key, false);
    NH.flash('原生变速：'+speedLabel(speed)+(key ? ' '+keyLabel(key) : ''));
  }catch(e){
    if(token===txToken){
      setSpeedUI(prevSpeed, false);
      setKeyUI(prevKey, false);
      NH.reportClientError?.('native_transform', e.message, '', {speed, key});
      NH.done('原生变速失败：'+e.message);
    }
  }finally{
    if(token===txToken){
      txBusy=false;
      setTransformBusy(false);
      if(txWantSpeed!==null || txWantKey!==null){
        const nextS=txWantSpeed == null ? speed : txWantSpeed;
        const nextK=txWantKey == null ? key : txWantKey;
        txWantSpeed=txWantKey=null;
        applyTransform(nextS, nextK);
      }
    }
  }
}

async function applySpeed(speed){
  return applyTransform(speed, NH.KEY || 0);
}
async function applyKey(key){
  key = Math.max(KEY_MIN, Math.min(KEY_MAX, parseInt(key, 10) || 0));
  if(key === (NH.KEY || 0)) return false;
  return applyTransform(currentTransformSpeed(), key);
}


async function stepPlaying(dir){
  if(NH.PLAYING_UID===null) return;
  if(!NH.isSelfPlaying()){
    const ok=await NH.load(NH.PLAYING_UID, false);   // 页面跳到 A，不打断 A
    if(!ok) return;
  }
  const n=nextIdx(dir); if(n!==null) seekIdx(n);
}

function songOrderUids(){
  const cur=NH.PLAYING_UID!==null && NH.PLAYING_UID!==undefined
    ? String(NH.PLAYING_UID) : (NH.S ? String(NH.S.uid) : '');
  const groups=NH.PLS||[];
  const has=g=>(g.items||[]).some(x=>String(x.uid)===cur);
  // 正在播放的歌优先；没有播放时用当前查看的歌。
  let g=groups.find(x=>x.id===NH.SEL_LIST && has(x)) || groups.find(has);
  const items=g ? (g.items||[]) : (NH.LIB||[]);
  return [...new Set(items.map(x=>String(x.uid)).filter(Boolean))];
}
function stepSong(dir){
  const uids=songOrderUids();
  if(!uids.length) return;
  if(NH.playMode === 'shuffle'){
    const target = NH.takeShuffleUid?.(uids, NH.currentPlayUid?.());
    if(!target) return;
    const follow = NH.S && String(NH.S.uid) === String(NH.PLAYING_UID);
    if(follow) NH.load(target, true);
    else playTarget(target);
    return;
  }
  const cur=NH.PLAYING_UID!==null && NH.PLAYING_UID!==undefined
    ? String(NH.PLAYING_UID) : (NH.S ? String(NH.S.uid) : '');
  let at=uids.indexOf(cur);
  if(at<0) at=dir>0?-1:0;
  const target=uids[(at+dir+uids.length)%uids.length];
  if(!target) return;
  const follow = NH.S && String(NH.S.uid) === String(NH.PLAYING_UID);
  if(follow) NH.load(target, true);
  else playTarget(target);
}

async function openRematchMenu(){
  if(!NH.S || NH.BUSY) return;
  if(NH.VIEW_MODE==='lrc' && !await NH.load(NH.S.uid, false, 'normal')) return;
  const song=NH.S;
  document.querySelectorAll('.menu').forEach(m=>m.remove());
  NH.busy('匹配中…'); NH.lock(document.getElementById('rem'), true);
  let d;
  try{
    d = await NH.api('/api/rematch',{action:'rematch', uid:song.uid,
      duration:(song.duration || (NH.isSelfPlaying()?NH.playback.duration():0))});
  }catch(err){
    NH.done('匹配失败：'+err.message); NH.lock(null,false); return;
  }
  if(NH.S!==song || NH.VIEW_MODE==='lrc'){ NH.lock(null,false); return; }
  if(!d.candidates || !d.candidates.length){
    const msg = d.status==='network_error' ? '网络请求失败，请稍后重试'
      : d.status==='no_lyrics' ? '找到了候选，但没有可用歌词'
      : '没找到候选，可以试试手动导入 lrc';
    NH.done(msg); NH.lock(null,false); return;
  }
  NH.flash(`找到 ${d.candidates.length} 个候选`); NH.lock(null,false);
  const box=document.createElement('div'); box.className='menu'; box.style.maxWidth='520px';
  box.innerHTML='<div style="font-size:12px;color:var(--muted);padding:4px 8px">选一个（分数越高越可能是同一版）· 候选来自网络，不读本地缓存</div>';
  d.candidates.forEach(c=>{
    const b=document.createElement('button');
    const mm=Math.floor(c.duration/60), ss=String(Math.round(c.duration%60)).padStart(2,'0');
    const delta=(c.delta===null||c.delta===undefined)?'' : (c.delta>=0?'+':'')+c.delta+'s';
    b.innerHTML=`${NH.esc(c.name)} · ${NH.esc(c.artist)} · ${mm}:${ss} ${NH.esc(delta)} · ${NH.esc(c.score)}`;
    if(!c.id){                       // 没有 id 的条目不可切换
      b.onclick=ev=>{ev.stopPropagation(); NH.flash('当前用的就是这条');};
      b.style.opacity='.6';
    }else b.onclick=async ev=>{ev.stopPropagation();
      if(NH.S!==song || NH.VIEW_MODE==='lrc'){ box.remove(); return; }
      box.remove();
      NH.busy('换歌词中…');
      try{
        const d=await NH.api('/api/pick',{action:'pick', uid:song.uid, id:c.id,
          version:NH.LRC_VERSION || (NH.S && NH.S.version)});
        if(!d.ok){ NH.done(d.error||'换歌词失败'); return; }
        if(NH.S!==song || NH.VIEW_MODE==='lrc') return;
        NH.NO_MATCH.delete(String(d.uid || song.uid));
        await NH.load(d.uid || song.uid);        // 重新拉这一首（已换新歌词）
        NH.loadLib();
        NH.flash(`已换成 ${c.name}（${d.lines} 行歌词）`);
      }catch(err){ NH.done('换歌词失败：'+err.message); }
    };
    box.appendChild(b);
  });
  document.body.appendChild(box);
  const r0=document.getElementById('rem').getBoundingClientRect();
  const bw=box.offsetWidth||420, bh=box.offsetHeight||200;
  let left=Math.min(r0.left, window.innerWidth-bw-12);
  left=Math.max(12,left);
  let top=r0.bottom+6;
  if(top+bh>window.innerHeight-12) top=Math.max(12, r0.top-bh-6);   // 放不下就往上开
  box.style.left=left+'px'; box.style.top=top+'px';
}
NH.openRematchMenu = openRematchMenu;

async function toggleLineLoop(){
  if(NH.PLAYING_UID===null) return;
  if(!NH.isSelfPlaying()){
    const ok=await NH.load(NH.PLAYING_UID, false);
    if(!ok) return;
  }
  NH.loop=!NH.loop;
  if(NH.loop){
    const items=navItems();
    const cur=idxAt(NH.playback.currentSongTime());
    const hit=items.find(x=>x.i>=cur) || items[0];
    NH.LOOP_ROW = hit? hit.i : -1;
  }
  syncLoopBtn();
  syncNativeLoop();
}

// ── 播放模式：列表循环 / 单曲循环 / 随机播放 ──────────
const PLAY_MODE_ORDER = NH.PLAY_MODE_ORDER, PLAY_MODE_LABEL = NH.PLAY_MODE_LABEL;
const initialPlayMode = (CFG.player && CFG.player.ui && CFG.player.ui.play_mode);
const songLoopBtn = document.getElementById('songloop');
function initPlaybackState(){
  NH.KEY = NH.KEY || 0;
  NH.playMode = PLAY_MODE_ORDER.includes(initialPlayMode) ? initialPlayMode : 'list';
  NH.PLAY_ITEM = null;
  NH.shufflePool = [];
  NH.shuffleListKey = '';
}
NH.toggleLineLoop = toggleLineLoop;


Object.assign(NH, {syncPlayBtn, stepPlaying, navItems, markPlaying, markViewing, applySpeed, applyKey, setKeyUI, setSpeedUI,
  openKeyPicker, openSpeedPicker, closeValueMenu, commitAudio, playTarget, syncBackPlaying, stepSong, togglePlayPause, viewLines, lineT, isMetaLine, idxAt, seekIdx, selectLine, playLine, nextIdx, highlight, fmtTime, paintTransport, paintTicks, seekToClientX, songOrderUids, syncNativeLoop});
})();

/* 播放传输层：seek/按钮/速率/媒体键 */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
const PL=((window.__CFG||{}).player)||{};
function bindTransport(){
  const seek=document.getElementById('seek');
  let dragging=false;
  seek.addEventListener('mousedown', e=>{ dragging=true; NH.seekToClientX(e.clientX); });
  document.addEventListener('mousemove', e=>{ if(dragging) NH.seekToClientX(e.clientX); });
  document.addEventListener('mouseup', ()=>{ dragging=false; });
  document.getElementById('play2').onclick=()=>NH.togglePlayPause();
  document.getElementById('back10').onclick=()=>{ if(NH.PLAYING_UID===null) return;
    NH.playback.seekSong(Math.max(0, NH.playback.currentSongTime()-10)); };
  document.getElementById('fwd10').onclick=()=>{ if(NH.PLAYING_UID===null) return;
    NH.playback.seekSong(Math.min(NH.playback.duration(), NH.playback.currentSongTime()+10)); };
  document.getElementById('volume').oninput=e=>{ const v=NH.playback.setVolume(e.target.value); NH.playback.setMuted(v===0); NH.paintTransport(); };
  document.getElementById('mute').onclick=()=>{ NH.playback.toggleMuted(); NH.paintTransport(); };
  ['timeupdate','loadedmetadata','durationchange','play','pause','volumechange'].forEach(ev=>
    NH.au.addEventListener(ev, ()=>{ NH.paintTransport(); if(ev==='loadedmetadata') NH.paintTicks(); }));
}
function initRate(){
  const el=document.getElementById('rate');
  if(!el) return;
  el.min=PL.speed_min ?? 0.5;
  el.max=PL.speed_max ?? 1.25;
  el.step='any';
  const v=Math.min(+el.max, Math.max(+el.min, +el.value||1));
  el.value=v; if(typeof el.dispatchEvent==='function') el.dispatchEvent(new Event('input'));
}
function initMediaKeys(){
  NH.mediaPrev = () => NH.stepSong(-1);
  NH.mediaNext = () => NH.stepSong(1);
  NH.mediaToggle = () => NH.togglePlayPause();
}
Object.assign(NH, {transport:{bindTransport, initRate, initMediaKeys}});
})();

/* 播放模式：列表/单曲/随机 */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
const songLoopBtn = document.getElementById('songloop');
const ORDER = NH.PLAY_MODE_ORDER, LABEL = NH.PLAY_MODE_LABEL;
function playModeIcon(mode){
  const a='fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"';
  if(mode === 'shuffle'){
    return `<svg class="pm-icon" viewBox="0 0 24 24" aria-hidden="true"><g ${a}><path d="M2 18h1.4c1.3 0 2.5-.6 3.3-1.7l6.1-8.6c.8-1.1 2-1.7 3.3-1.7H22"/><path d="m18 2 4 4-4 4"/><path d="M2 6h1.9c1.5 0 2.9.9 3.6 2.2"/><path d="M22 18h-5.9c-1.3 0-2.6-.7-3.3-1.8l-.5-.8"/><path d="m18 14 4 4-4 4"/></g></svg>`;
  }
  if(mode === 'one'){
    return `<svg class="pm-icon" viewBox="0 0 24 24" aria-hidden="true"><g ${a}><path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/><path d="M11 10h1v4"/></g></svg>`;
  }
  return `<svg class="pm-icon" viewBox="0 0 24 24" aria-hidden="true"><g ${a}><path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/></g></svg>`;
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
