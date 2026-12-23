import * as timeline from "../lyrics/timeline.js";
import {createSourceSwitcher} from './source-switch.js';
import {SPEED_VALUES, normalizeSpeed, speedLabel, keyLabel, fmtTime} from './player-values.js';

export {SPEED_VALUES, normalizeSpeed, speedLabel, keyLabel};
const PLAY_MODE_ORDER = ['list', 'one', 'shuffle'];
const KEY_MIN = -6, KEY_MAX = 6;
const TOGGLE_DEBOUNCE_MS = 320;

// Viewed-song identity is stable for one document; line and library ports are read-only.
// The owner creates its own playing state unless a standalone fixture supplies one.
// The optional view port can be omitted for DOM-free playback.
export function createPlayer({
  audio, controller, session, viewedSong, readerLines, viewMode, lyricOffset, setCurrentLine,
  editorRows, selectEditorRow, setWavePosition, view = {},
  songOrder, findSong, markLibraryPlaying, loadSong, api, done, flash, reportClientError,
  playerConfig = {}, playing = {}, now = () => performance.now(),
}) {
let txBusy = false;
let txToken = 0;
let txWantSpeed = null;
let txWantKey = null;
let configVersion = 0;
let accompanimentPort=null;
// The switch can be on while separation is pending and the mix is still loaded.
let activeSource='mix';
let accompanimentIntent=0;
let sourceTx=0;
const sourceSwitcher=createSourceSwitcher({audio});

/* 播放模式：列表/单曲/随机 */
function syncPlayMode(){ view.syncPlayMode?.(playing.mode); }
// The composition root binds this static control once per page.
function bindPlayMode(){
  view.bindPlayMode?.(cyclePlayMode);
  syncPlayMode();
}
function bindAccompaniment(){
  view.bindAccompaniment?.(toggleAccompaniment);
  syncAccompaniment();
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
function syncPlayControls(){ view.syncPlayControls?.(playing.uid != null); }
function syncLoopBtn(){ view.syncLoopBtn?.(playing.loop); }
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
  configVersion++;
  playing.loop=false; playing.loopRow=-1; syncLoopBtn(); syncNativeLoop();
}
function restoreLoadedPlayback(sourceToken, versionAtLoad){
  if(playing.source!==sourceToken || configVersion!==versionAtLoad) return;
  if(playing.loop) syncNativeLoop();
  if(txBusy) return;
  const rate=normalizeSpeed(playing.rate ?? 1);
  const key=Math.max(KEY_MIN, Math.min(KEY_MAX, parseInt(playing.key, 10) || 0));
  if(rate===1 && key===0) return;
  if(typeof controller?.setTransform!=='function') return;
  Promise.resolve(controller.setTransform(rate,key)).catch(error=>{
    if(playing.source!==sourceToken) return;
    reportClientError?.('native_transform', error?.message || String(error), '', {rate, key});
  });
}

function sourceUrl(song, accompaniment=false){
  const base=song?.audio || ('/audio/'+encodeURIComponent(song?.uid ?? ''));
  if(!accompaniment) return base;
  const hashAt=base.indexOf('#');
  let withoutHash=hashAt<0?base:base.slice(0,hashAt);
  const hash=hashAt<0?'':base.slice(hashAt);
  withoutHash=withoutHash.replace(/([?&])source=[^&]*&?/g,(_m,prefix)=>prefix==='?'&&withoutHash.includes('&')?'?':'');
  withoutHash=withoutHash.replace(/[?&]$/,'');
  return withoutHash+(withoutHash.includes('?')?'&':'?')+'source=accompaniment'+hash;
}
function canAccompaniment(info){
  return !!info && info.capability?.state!=='unavailable' && info.cache!=='pure';
}
function syncAccompaniment(){
  const uid=playing.uid;
  const info=uid==null?null:accompanimentPort?.getState(uid);
  const available=canAccompaniment(info);
  const active=activeSource==='accompaniment';
  // A pending intent is not an active accompaniment source. When cache or
  // capability becomes unavailable, drop the intent instead of letting the
  // button claim "on" until a terminal callback arrives.
  if(playing.accompaniment && !available && !active){
    playing.accompaniment=false;
    accompanimentIntent++;
    sourceTx++;
  }
  view.syncAccompaniment?.({hasSong:uid!=null, intent:!!playing.accompaniment,
    active, available, cache:info?.cache, job:info?.job || 'none'});
}
function onAccompanimentStateChanged(uid){
  if(uid != null && (playing.uid == null || String(uid)!==String(playing.uid))) return;
  syncAccompaniment();
}
function setAccompanimentPort(port){
  accompanimentPort=port;
  syncAccompaniment();
}
async function sourceSwitchTarget(uid, enabled, transaction){
  const current=()=>sourceTx===transaction && String(playing.uid)===uid
    && playing.accompaniment===enabled;
  const result=await sourceSwitcher.switchTo(sourceUrl(playing.item,enabled),{
    key:playing.key,
    getCurrentTime:()=>controller.currentSongTime?.(),
    getDuration:()=>controller.duration?.(),
    isCurrent:current,
    onBegin:(snapshot,token)=>controller.beginSourceTransition?.(snapshot,token),
    onFinish:(_result,token)=>controller.endSourceTransition?.(token),
  });
  if(result.stale || !current()) return false;
  activeSource=result.finalSource;
  playing.accompaniment=activeSource==='accompaniment';
  if(!result.ok){
    accompanimentIntent++;
    const {error,rollbackError,pauseError,rolledBack}=result;
    const detail=error?.message || '音频读取失败';
    reportClientError?.('accompaniment_switch',detail,error?.stack,{uid,enabled,rolledBack,
      finalSource:activeSource,rollbackError:rollbackError?.message,pauseError:pauseError?.message});
    // A failed load leaves the requested URL in the native facade. Discard it
    // so Play can retry this song rather than resuming an unconfirmed source.
    if(!activeSource) audio.src='';
    const recovery=rolledBack ? `已恢复${playing.accompaniment?'伴奏':'原曲'}`
      : activeSource ? `最终音源已确认：${playing.accompaniment?'伴奏':'原曲'}`
        : pauseError ? '音源未知且未能暂停，请手动停止后重新播放'
          : '音源未知且已暂停，请重新播放';
    done?.(`音源切换失败，${recovery}：${detail}`);
    // A failed switch may mean the previously-known cache disappeared. Re-read
    // the song state so the next click can trigger a rebuild instead of
    // repeating the same failed load forever.
    try{
      const refreshed=accompanimentPort.refreshState?.(uid,{force:true});
      refreshed?.catch?.(()=>{});
    }catch(_){}
  }
  syncAccompaniment();
  syncPlayBtn();
  paintTicks();
  return result.ok;
}
function toggleAccompaniment(){
  if(playing.uid==null || !playing.item || !accompanimentPort) return false;
  const uid=String(playing.uid), next=!playing.accompaniment;
  const info=accompanimentPort.getState(uid);
  if(next && !canAccompaniment(info)) return false;
  const intent=++accompanimentIntent;
  const transaction=++sourceTx;
  playing.accompaniment=next;
  syncAccompaniment();
  if(!next){
    // Turning off during a cache probe or a job only revokes the intent.
    if(activeSource==='mix' && !sourceSwitcher.isPending?.()) return true;
    return sourceSwitchTarget(uid,false,transaction);
  }
  accompanimentPort.retryModelProbe?.();
  const stillCurrent=()=>intent===accompanimentIntent && String(playing.uid)===uid
    && playing.accompaniment;
  const clearIntent=()=>{
    if(!stillCurrent()) return;
    playing.accompaniment=false;
    accompanimentIntent++;
    sourceTx++;
    syncAccompaniment();
  };
  const activate=resolved=>{
    if(!stillCurrent()) return false;
    if(!canAccompaniment(resolved)){
      clearIntent();
      return false;
    }
    if(resolved.cache==='ready') return sourceSwitchTarget(uid,true,transaction);
    return requestForAccompaniment(uid,intent);
  };
  if(!info.known && !['queued','running','canceling'].includes(info.job)){
    return accompanimentPort.refreshState(uid).then(activate,error=>{
      if(!stillCurrent()) return false;
      clearIntent();
      // The vocals owner logs failed refreshes; the player only restores the
      // prior intent and keeps this non-playback failure out of the error UI.
      return false;
    });
  }
  return activate(info);
}
function requestForAccompaniment(uid,intent){
  let cancelRetry=0;
  let expectedJobId=null;
  let terminalHandled=false;
  const onTerminal=(outcome)=>{
    if(terminalHandled) return;
    if(outcome?.state==='started'){
      expectedJobId=outcome.jobId||expectedJobId;
      return;
    }
    if(expectedJobId && outcome?.jobId && String(expectedJobId)!==String(outcome.jobId)) return;
    if(intent!==accompanimentIntent || String(playing.uid)!==uid || !playing.accompaniment) return;
    if(outcome?.state==='done' && outcome.result?.has_vocals){
      sourceSwitchTarget(uid,true,++sourceTx);
      return;
    }
    if(outcome?.state==='canceled' && outcome?.retryable && !outcome?.userCanceled
        && cancelRetry===0){
      cancelRetry++;
      const retry=accompanimentPort.request(uid,onTerminal);
      expectedJobId=retry?.jobId||null;
      return;
    }
    playing.accompaniment=false;
    accompanimentIntent++;
    sourceTx++;
    syncAccompaniment();
  };
  const requested=accompanimentPort.request(uid,onTerminal);
  expectedJobId=requested?.jobId||expectedJobId;
  if(requested?.state==='done'){
    terminalHandled=true;
    if(requested.result?.has_vocals){
      sourceSwitchTarget(uid,true,sourceTx);
    }else{
      playing.accompaniment=false;
      accompanimentIntent++;
      sourceTx++;
      syncAccompaniment();
    }
    return true;
  }
  if(requested?.state==='canceling') done?.('人声分离正在取消，完成后自动重新开始');
  else done?.('人声分离中，完成后自动开启伴奏');
  return true;
}

function loadSource(song){
  if(!song) return;
  const prev=playing.uid;
  if(prev!==null && prev!==undefined && String(prev)!==String(song.uid)) closeLineLoop();
  session.begin('seek'); session.begin('lineplay');
  const switched = prev !== null && prev !== undefined
    && String(prev) !== String(song.uid);
  const transitioning=!!sourceSwitcher.isPending?.();
  if(switched) resetSpeedTo1();
  if(switched || transitioning){
    sourceSwitcher.invalidate();
    sourceTx++;
    accompanimentIntent++;
    if(switched){
      playing.accompaniment=false;
      activeSource='mix';
    }else{
      activeSource=playing.accompaniment?'accompaniment':'mix';
    }
  }
  playing.uid = song.uid;
  playing.item = {uid: song.uid, title: song.title, artist: song.artist, audio: song.audio};
  playing.source++;
  markShufflePlayed(song.uid);
  setTransformBusy(txBusy);
  markLibraryPlaying();
  if(!activeSource) activeSource='mix';
  const versionAtLoad=configVersion;
  audio.src = sourceUrl(song, activeSource==='accompaniment');
  const sourceToken=playing.source;
  audio.preload().then(()=>restoreLoadedPlayback(sourceToken, versionAtLoad)).catch(()=>{});
  paintTicks();
  view.paintTitle?.(song.title, song.artist);
  syncPlayBtn(); syncPlayControls();
  syncBackPlaying();
  syncAccompaniment();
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
  const song = viewedSong();
  const diff = playing.uid != null && playing.item && song
    && String(playing.uid) !== String(song.uid);
  view.syncBackPlaying?.(!!diff);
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
  const mode=viewMode();
  const line=mode==='lrc' ? null : readerLines()[i];
  setCurrentLine(i);
  view.highlight?.(i, {editing:mode==='lrc', paused:audio.paused, metadata:!!isMetaLine(line)});
}

// ── 自绘播放条 ────────────────────────────────
function paintTransport(){
  view.paintTransport?.(controller.snapshot(), audio.paused, audio.muted || audio.volume===0);
}
function paintTicks(){
  // 只有正在查看的歌就是正在播放的歌，竖线才有意义。
  const duration=playing.uid!==undefined && isSelfPlaying() ? controller.duration() : 0;
  view.paintTicks?.(duration ? navItems() : [], duration);
}
function seekToClientX(x){
  if(playing.uid===null) return;
  const ratio=view.seekRatioAt?.(x);
  if(ratio == null) return;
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
  if(!activeSource){
    loadSource(playing.item);
    playFromStart(playing.item);
    return;
  }
  controller.toggle();
}
function syncPlayBtn(){ view.syncPlayBtn?.(audio.paused); }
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
  // Retire the previous song's in-flight transform and any queued adjustment.
  configVersion++;
  txToken++;
  txBusy=false;
  txWantSpeed=null;
  txWantKey=null;
  setSpeedUI(1, false);
  view.resetRateInput?.();
  playing.rate=1; playing.key=0;
  setKeyUI(0, false);
  if(controller) controller.setTransform(1, 0).catch(()=>{});
}
function currentTransformSpeed(){
  // The range may hold a not-yet-applied value (e.g. during a keyboard change).
  return normalizeSpeed(view.readRateInput?.() ?? playing.rate);
}
function setSpeedUI(speed, busy){
  view.paintSpeed?.(normalizeSpeed(speed), !!busy || !speedTarget());
}
function setKeyUI(key, busy){
  key = Math.max(KEY_MIN, Math.min(KEY_MAX, parseInt(key, 10) || 0));
  playing.key = key;
  view.paintKey?.(key, !!busy || !speedTarget());
}
function setTransformBusy(busy){
  if(busy) closeValueMenu();
  view.setRateDisabled?.(!!busy);
  setKeyUI(playing.key || 0, !!busy);
  view.paintSpeedPicker?.(currentTransformSpeed(), !!busy || !speedTarget());
}

function closeValueMenu(){ view.closeValueMenu?.(); }
function openKeyPicker(){
  if(txBusy) return;
  view.openKeyPicker?.([6,5,4,3,2,1,0,-1,-2,-3,-4,-5,-6], playing.key || 0, applyKey);
}
function openSpeedPicker(){
  if(txBusy) return;
  view.openSpeedPicker?.(SPEED_VALUES, currentTransformSpeed(), v=>{ setSpeedUI(v, false); applySpeed(v); });
}


async function applyTransform(speed, key){
  speed = normalizeSpeed(speed);
  key = Math.max(KEY_MIN, Math.min(KEY_MAX, parseInt(key, 10) || 0));
  if(txBusy){ txWantSpeed=speed; txWantKey=key; return; }
  const target=speedTarget();
  if(!target){ setKeyUI(key, false); setSpeedUI(speed, false); return; }
  const token=++txToken;
  configVersion++;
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
  configVersion++;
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
  playing.accompaniment = false;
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
  initPlaybackState, bindPlayMode, bindAccompaniment,
  loadSource, commitAudio, playTarget, playFromStart, stepSong, togglePlayPause,
  toggleAccompaniment, setAccompanimentPort, syncAccompaniment, onAccompanimentStateChanged,
  closeLineLoop, toggleLineLoop, syncNativeLoop, stepPlaying,
  setPlayMode, cyclePlayMode, syncPlayMode, takeShuffleUid, songOrderUids,
  syncPlayBtn, syncBackPlaying, paintTransport, paintTicks, seekToClientX,
  applySpeed, applyKey, setKeyUI, setSpeedUI, openKeyPicker, openSpeedPicker, closeValueMenu,
  viewLines,
  lineT, isMetaLine, navItems, idxAt, seekIdx, selectLine, playLine, nextIdx, highlight, fmtTime,
};
}
