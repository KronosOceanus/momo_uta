import * as timeline from "../lyrics/timeline.js";

/* 播放纯函数：速度档位与标签 */
export const SPEED_VALUES = Object.freeze([1.25, 1.2, 1.1, 1.0, 0.9, 0.8, 0.7, 0.6, 0.5]);
export function normalizeSpeed(speed){
  speed = Math.max(0.5, Math.min(1.25, +speed || 1));
  return SPEED_VALUES.reduce((best, v) =>
    Math.abs(v - speed) < Math.abs(best - speed) ? v : best, SPEED_VALUES[0]);
}
export function speedLabel(speed){
  const text=(+speed || 1).toFixed(2).replace(/0$/, '');
  return text + '×';
}
export function keyLabel(key){
  return key ? (key > 0 ? '+' + key : String(key)) : '原调';
}
const PLAY_MODE_ORDER = ['list', 'one', 'shuffle'];
const PLAY_MODE_LABEL = {list: '列表循环', one: '单曲循环', shuffle: '随机播放'};
const KEY_MIN = -6, KEY_MAX = 6;
const TOGGLE_DEBOUNCE_MS = 320;

// Viewed-song identity is stable for one document; line and library ports are read-only.
// The owner creates its own playing state unless a standalone fixture supplies one.
export function createPlayer({
  audio, controller, session, viewedSong, readerLines, viewMode, lyricOffset, setCurrentLine,
  editorRows, editorHasSelection, selectEditorRow, setWavePosition, paintReaderLine,
  songOrder, findSong, markLibraryPlaying, loadSong, api, done, flash, reportClientError,
  playerConfig = {}, playing = {}, document = globalThis.document,
  now = () => performance.now(),
  viewport = () => ({width: innerWidth, height: innerHeight}),
}) {
let txBusy = false;
let txToken = 0;
let txWantSpeed = null;
let txWantKey = null;

/* 播放模式：列表/单曲/随机 */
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
function syncPlayMode(){
  const button = document.getElementById('songloop');
  if(!button) return;
  const label = PLAY_MODE_LABEL[playing.mode] || PLAY_MODE_LABEL.list;
  button.innerHTML = `<span class="pm-label">${label}</span>${playModeIcon(playing.mode)}`;
  button.classList.add('on');
}
// The composition root binds this static control once per page.
function bindPlayMode(){
  const button = document.getElementById('songloop');
  if(button) button.onclick = () => cyclePlayMode();
  syncPlayMode();
}
let modeSaveSeq=0;
function resetShufflePool(uids,current){ const uniq=[...new Set((uids||[]).map(String).filter(Boolean))]; playing.shuffleListKey=uniq.slice().sort().join('\n'); playing.shufflePool=uniq.filter(u=>u!==String(current||'')).sort(()=>Math.random()-0.5); }
function currentPlayUid(){
  if(playing.uid != null) return String(playing.uid);
  const viewed = viewedSong();
  return viewed ? String(viewed.uid) : '';
}
function applyPlayMode(mode){
  playing.mode=mode;
  if(mode==='shuffle') resetShufflePool(songOrderUids(),currentPlayUid());
  else { playing.shufflePool=[]; playing.shuffleListKey=''; }
  syncPlayMode();
}
function setPlayMode(mode,persist){
  if(!PLAY_MODE_ORDER.includes(mode)) mode='list';
  const prev=playing.mode;
  applyPlayMode(mode);
  if(persist&&api){
    const seq=++modeSaveSeq;
    api('/api/play_mode',{mode}).then(r=>{
      if(seq!==modeSaveSeq) return;
      if(r&&r.ok===false){ applyPlayMode(prev); done(r.error||'播放模式保存失败'); }
      else if(r&&r.warning) done(r.warning);
    }).catch(e=>{
      if(seq!==modeSaveSeq) return;
      applyPlayMode(prev);
      done('播放模式保存失败：'+e.message);
    });
  }
}
function cyclePlayMode(){ setPlayMode(PLAY_MODE_ORDER[(PLAY_MODE_ORDER.indexOf(playing.mode)+1)%PLAY_MODE_ORDER.length],true); }
function markShufflePlayed(uid){ if(playing.mode!=='shuffle'||!uid)return; const u=String(uid); playing.shufflePool=(playing.shufflePool||[]).filter(x=>String(x)!==u); }
function takeShuffleUid(uids,current){ const list=[...new Set((uids||[]).map(String).filter(Boolean))]; const key=list.slice().sort().join('\n'); if(key!==playing.shuffleListKey) resetShufflePool(list,current); else playing.shufflePool=(playing.shufflePool||[]).filter(u=>list.includes(String(u))&&String(u)!==String(current||'')); if(!playing.shufflePool.length) resetShufflePool(list,current); return playing.shufflePool.length?playing.shufflePool.shift():(list[0]||null); }
function isSelfPlaying(){
  const viewed = viewedSong();
  return !!(viewed && playing.uid !== null && String(playing.uid) === String(viewed.uid));
}
// 播放器 · 统一播放层与播放条
function syncPlayControls(){
  const on = playing.uid !== null && playing.uid !== undefined;
  ['prev','next','loop','play2','back10','fwd10'].forEach(id=>{
    const el=document.getElementById(id); if(el) el.disabled=!on;
  });
  const seek=document.getElementById('seek'); if(seek) seek.classList.toggle('off', !on);
}
function syncLoopBtn(){
  const b=document.getElementById('loop'); if(!b) return;
  b.textContent = '单句循环：' + (playing.loop ? '开' : '关');
  b.classList.toggle('on', playing.loop);
}
function syncNativeLoop(){
  if(!audio || !audio.isNative || !controller) return;
  if(!playing.loop){ controller.clearLoop?.().catch(()=>{}); return; }
  const items=navItems();
  const at=items.findIndex(x=>x.i===playing.loopRow);
  if(at<0) return;
  const start=items[at].t;
  const end=(at+1<items.length) ? items[at+1].t : start+8;
  controller.setLoop(start, Math.min(end, audio.duration || end),
                      controller.currentSongTime()).catch(e=>{
    reportClientError?.('native_loop', e.message, '', {start, end});
  });
}
function closeLineLoop(){
  if(!playing.loop) return;
  playing.loop=false; playing.loopRow=-1; syncLoopBtn(); syncNativeLoop();
}

function loadSource(song){
  if(!song) return;
  const prev=playing.uid;
  if(prev!==null && prev!==undefined && String(prev)!==String(song.uid)) closeLineLoop();
  session.begin('seek'); session.begin('lineplay');
  const switched = prev !== null && prev !== undefined
    && String(prev) !== String(song.uid);
  if(switched) resetSpeedTo1();
  playing.uid = song.uid;
  playing.item = {uid: song.uid, title: song.title, artist: song.artist, audio: song.audio};
  playing.source++;
  markShufflePlayed(song.uid);
  setTransformBusy(txBusy);
  markLibraryPlaying();
  audio.src = song.audio || ('/audio/'+encodeURIComponent(song.uid));
  audio.preload().catch(()=>{});
  paintTicks();
  document.getElementById('ttl').textContent = '▶ ' + song.title + (song.artist?' · '+song.artist:'');
  syncPlayBtn(); syncPlayControls();
  syncBackPlaying();
}

function commitAudio(song = viewedSong()){ return loadSource(song); }

function playTarget(uid){
  const item = findSong(uid);
  if(!item){
    done?.('歌曲不可用');
    return false;
  }
  commitAudio(item);
  playFromStart(item);
  return true;
}

function syncBackPlaying(){
  const b=document.getElementById('backplaying');
  if(!b) return;
  const song = viewedSong();
  const diff = playing.uid != null && playing.item && song
    && String(playing.uid) !== String(song.uid);
  b.hidden = !diff;
}

// ── 统一播放层
// ── 统一播放层：普通视图与编辑表格共用同一套时间语义 ──
function viewLines(){ return viewMode()==='lrc' ? editorRows() : readerLines(); }
const lineT = row => timeline.lineT(row, lyricOffset());
const {isMetaLine} = timeline;
const idxAt = time => timeline.idxAt(viewLines(), time, lyricOffset());
const navItems = () => timeline.navItems(viewLines(), lyricOffset());
// ── 精确定位：旧声音立刻停 → 定位 → 能出声了再继续播 ──
function seekIdx(i){
  const ls=viewLines(); const l=ls[i];
  if(timeline.playableTime(l, lyricOffset())===null) return;
  if(playing.uid!==viewedSong().uid) commitAudio();
  const t=Math.max(0, lineT(l));
  controller.seekSong(t);                                  // 统一按 songTime 定位
  highlight(i);
  if(playing.loop && !isMetaLine(viewLines()[i])){ playing.loopRow=i; syncNativeLoop(); }
  if(viewMode()==='lrc') selectEditorRow(i, {clearSelection:true});
}
function selectLine(i){
  const ls=viewLines(); const l=ls[i];
  if(timeline.playableTime(l, lyricOffset())===null) return;
  const song = viewedSong();
  if(song && String(playing.uid) === String(song.uid)){
    seekIdx(i);                         // 正在播这首：跳转，保持播放/暂停状态
  }else{
    setWavePosition(song.uid, lineT(l));        // 查看另一首：只移动波形头
    highlight(i);                       // 只高亮，不碰音频
  }
}

async function playLine(i){
  const song = viewedSong();
  if(!song) return;
  const ls=viewLines(); const l=ls[i];
  if(timeline.playableTime(l, lyricOffset())===null) return;
  setWavePosition(song.uid, lineT(l));
  if(String(playing.uid)!==String(song.uid)) commitAudio();
  const seq=session.begin('lineplay');
  const ok=await controller.seekSong(Math.max(0, lineT(l)));
  if(!ok || !session.isCurrent('lineplay', seq) || viewedSong() !== song) return;
  await controller.play().catch(()=>{});
  if(!session.isCurrent('lineplay', seq) || viewedSong() !== song) return;
  highlight(i);
}

function nextIdx(dir){
  const items=navItems(); if(!items.length) return null;
  const i=idxAt(controller.currentSongTime());
  const at=items.findIndex(x=>x.i===i);
  if(at<0) return items[0].i;              // 开头之前：上一句/下一句都停在第一句
  if(dir>0) return items[Math.min(at+1, items.length-1)].i;
  return items[Math.max(at-1, 0)].i;
}
function highlight(i){
  const lines=viewLines();
  setCurrentLine(i);
  if(viewMode()==='lrc'){
    document.querySelectorAll('.lerow').forEach(el=>
      el.classList.toggle('cur', +el.dataset.i===i));
    // 播放中不自动滚动表格，避免换行时画面卡顿。
    if(!editorHasSelection() && audio.paused)
      document.querySelector(`.lerow[data-i="${i}"]`)?.scrollIntoView({block:'nearest'});
    return;
  }
  const elements=document.querySelectorAll('.ln');
  elements.forEach((el,k)=>el.classList.toggle('on', k===i && !isMetaLine(lines[k])));
  if(!isMetaLine(lines[i])) elements[i]?.scrollIntoView({block:'center'});
  paintReaderLine(i);
}


// ── 自绘播放条 ────────────────────────────────
function fmtTime(t){
  if(!isFinite(t)||t<0) t=0;
  const m=Math.floor(t/60), s=Math.floor(t%60);
  return `${m}:${String(s).padStart(2,'0')}`;
}
function paintTransport(){
  const snap=controller.snapshot();
  const dur=snap.duration;
  const cur=snap.songTime;
  document.getElementById('tcur').textContent=fmtTime(cur);
  document.getElementById('tdur').textContent=fmtTime(dur);
  const pct=dur?Math.min(100, cur/dur*100):0;
  document.getElementById('fill').style.width=pct+'%';
  document.getElementById('thumb').style.left=pct+'%';
  document.getElementById('play2ico').textContent = audio.paused ? '▶' : '⏸';
  document.getElementById('mute').textContent = audio.muted||audio.volume===0 ? '🔇' : '🔊';
}
function paintTicks(){
  const box=document.getElementById('ticks'); box.innerHTML='';
  // 只有正在查看的歌就是正在播放的歌，竖线才有意义。
  if(playing.uid===undefined || !isSelfPlaying()) return;
  const dur=controller.duration(); if(!dur) return;
  // LRC 模式下 EROWS 才是正在编辑的歌词；普通模式读播放行。
  const frag=document.createDocumentFragment();
  for (const {t: at} of navItems()) {
    const i=document.createElement('i');
    const pct=at/dur*100;
    i.style.left=Math.max(0, Math.min(100, pct))+'%';
    frag.appendChild(i);
  }
  box.appendChild(frag);
}
function seekToClientX(x){
  if(playing.uid===null) return;
  const r=document.getElementById('seek').getBoundingClientRect();
  const ratio=Math.max(0,Math.min(1,(x-r.left)/r.width));
  const dur=controller.duration();
  if(dur) controller.seekSong(ratio*dur);
  paintTransport();
}
let toggleAt=0;
function togglePlayPause(){
  const at=now();
  if(at-toggleAt<TOGGLE_DEBOUNCE_MS) return;              // 防止 pointerdown + click 连发
  toggleAt=at;
  if(playing.uid===null || playing.uid===undefined){
    // 底部播放按钮 / 空格 / 全局媒体键：没有播放源时从当前查看歌曲开始。
    if(viewedSong()){ commitAudio(); playFromStart(); }
    return;
  }
  controller.toggle();
}
function syncPlayBtn(){ const ico=document.getElementById('play2ico'); if(ico) ico.textContent = audio.paused ? '▶' : '⏸'; }
function playFromStart(song){
  song = song || viewedSong();
  if(!song) return;
  const uid = String(song.uid);
  const source = playing.source;
  const current = () => playing.source === source && String(playing.uid) === uid;
  audio.preload().then(async () => {
    if (!current()) return;
    if (await controller.seekSong(0) && current()) await controller.play();
  }).catch(()=>{});
}

function playingSong(){
  if(playing.uid===null || playing.uid===undefined) return null;
  if(playing.item && String(playing.item.uid)===String(playing.uid)) return playing.item;
  return findSong(playing.uid);
}
function speedTarget(){
  return playingSong();
}
function resetSpeedTo1(){
  setSpeedUI(1, false);
  const resetRate=document.getElementById('rate');
  if(resetRate) resetRate.value='1';
  playing.rate=1; playing.key=0;
  setKeyUI(0, false);
  if(controller) controller.setTransform(1, 0).catch(()=>{});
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
  playing.key = key;
  const kp=document.getElementById('keypick');
  if(kp) kp.textContent=keyLabel(key);
  if(kp) kp.disabled=!!busy || !speedTarget();
}
function setTransformBusy(busy){
  if(busy) closeValueMenu();
  const rate=document.getElementById('rate');
  if(rate) rate.disabled=!!busy;
  setKeyUI(playing.key || 0, !!busy);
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
  const {width, height} = viewport();
  let top=r.top-h-6;
  if(top<8) top=Math.min(height-h-8, r.bottom+6);
  let left=Math.min(r.left, width-w-8);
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
    [6,5,4,3,2,1,0,-1,-2,-3,-4,-5,-6], playing.key || 0,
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
  const prevSpeed=+playing.rate || 1;
  const prevKey=playing.key || 0;
  txBusy=true;
  setTransformBusy(true);
  try{
    if(!controller || typeof controller.setTransform!=='function')
      throw new Error('原生变速不可用');
    await controller.setTransform(speed, key);
    if(token!==txToken) return;
    playing.rate=speed; playing.key=key;
    setSpeedUI(speed, false);
    setKeyUI(key, false);
    flash('原生变速：'+speedLabel(speed)+(key ? ' '+keyLabel(key) : ''));
  }catch(e){
    if(token===txToken){
      setSpeedUI(prevSpeed, false);
      setKeyUI(prevKey, false);
      reportClientError?.('native_transform', e.message, '', {speed, key});
      done('原生变速失败：'+e.message);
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
  return applyTransform(speed, playing.key || 0);
}
async function applyKey(key){
  key = Math.max(KEY_MIN, Math.min(KEY_MAX, parseInt(key, 10) || 0));
  if(key === (playing.key || 0)) return false;
  return applyTransform(currentTransformSpeed(), key);
}


async function stepPlaying(dir){
  if(playing.uid===null) return;
  if(!isSelfPlaying()){
    const ok=await loadSong(playing.uid, false);   // 页面跳到 A，不打断 A
    if(!ok) return;
  }
  const n=nextIdx(dir); if(n!==null) seekIdx(n);
}

const songOrderUids = () => songOrder(currentPlayUid());
function stepSong(dir){
  const uids=songOrderUids();
  if(!uids.length) return;
  if(playing.mode === 'shuffle'){
    const target = takeShuffleUid(uids, currentPlayUid());
    if(!target) return;
    const follow = viewedSong() && String(viewedSong().uid) === String(playing.uid);
    if(follow) loadSong(target, true);
    else playTarget(target);
    return;
  }
  let at=uids.indexOf(currentPlayUid());
  if(at<0) at=dir>0?-1:0;
  const target=uids[(at+dir+uids.length)%uids.length];
  if(!target) return;
  const follow = viewedSong() && String(viewedSong().uid) === String(playing.uid);
  if(follow) loadSong(target, true);
  else playTarget(target);
}

async function toggleLineLoop(){
  if(playing.uid===null) return;
  if(!isSelfPlaying()){
    const ok=await loadSong(playing.uid, false);
    if(!ok) return;
  }
  playing.loop=!playing.loop;
  if(playing.loop){
    const items=navItems();
    const cur=idxAt(controller.currentSongTime());
    const hit=items.find(x=>x.i===cur) || items[0];
    playing.loopRow = hit? hit.i : -1;
  }
  syncLoopBtn();
  syncNativeLoop();
}

// ── 播放模式：列表循环 / 单曲循环 / 随机播放 ──────────
const initialPlayMode = playerConfig.ui?.play_mode;
function initPlaybackState(){
  playing.uid = null;
  playing.source = 0;
  playing.loop = false;
  playing.loopRow = -1;
  playing.rate = 1;
  playing.key = 0;
  playing.mode = PLAY_MODE_ORDER.includes(initialPlayMode) ? initialPlayMode : 'list';
  playing.item = null;
  playing.shufflePool = [];
  playing.shuffleListKey = '';
}

return {
  playingUid: () => playing.uid,
  playingItem: () => playing.item && {uid: playing.item.uid, title: playing.item.title,
    artist: playing.item.artist, audio: playing.item.audio},
  playMode: () => playing.mode,
  rate: () => playing.rate,
  key: () => playing.key,
  loopEnabled: () => playing.loop,
  loopRow: () => playing.loopRow,
  isSelfPlaying,
  initPlaybackState, bindPlayMode,
  loadSource, commitAudio, playTarget, playFromStart, stepSong, togglePlayPause,
  closeLineLoop, toggleLineLoop, syncNativeLoop, stepPlaying,
  setPlayMode, cyclePlayMode, syncPlayMode, takeShuffleUid, songOrderUids,
  syncPlayBtn, syncBackPlaying, paintTransport, paintTicks, seekToClientX,
  applySpeed, applyKey, setKeyUI, setSpeedUI, openKeyPicker, openSpeedPicker, closeValueMenu,
  viewLines,
  lineT, isMetaLine, navItems, idxAt, seekIdx, selectLine, playLine, nextIdx, highlight, fmtTime,
};
}
