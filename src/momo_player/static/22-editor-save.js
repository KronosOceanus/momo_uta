/* 编辑器保存：save / flush / conflict / overwrite */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
let PERSIST_PENDING=null;
async function persistCurrentLyrics(){
  if(!NH.S) return false;
  if(NH.VIEW_MODE==='lrc') return saveLrc(false, true);
  // 只处理歌词页（普通/振假名），不跟随当前播放歌曲，也不在别的页面写歌词。
  if(NH.VIEW_MODE!=='normal' && NH.VIEW_MODE!=='kana') return false;
  if(PERSIST_PENDING) return PERSIST_PENDING;
  const song=NH.S, mode=NH.VIEW_MODE;
  PERSIST_PENDING=(async()=>{
    try{
      const r=await NH.api('/api/lrc',{action:'persist', uid:song.uid, version:NH.S?.version});
      if(NH.S!==song) return false;
      if(r.conflict){
        const ok=await NH.load(song.uid, false, mode);
        if(ok !== false && NH.S && String(NH.S.uid)===String(song.uid))
          NH.done('歌词已在别处保存，已重新加载');
        else if(ok === false)
          NH.done('歌词已在别处保存，但重新加载失败');
        return false;
      }
      if(!r.ok) throw new Error(r.error||'保存失败');
      if(r.version){ NH.S.version=r.version; NH.LRC_VERSION=r.version; }
      if(r.already){
        NH.done('歌词已是 nhlrc');
        return true;
      }
      // 保存后按当前查看歌曲重新加载，让 ruby/credits/LINES 与服务端一致。
      const ok=await NH.load(song.uid, false, mode);
      if(NH.S && String(NH.S.uid)===String(song.uid))
        NH.done(ok === false ? '歌词已保存，但页面刷新失败' : '歌词已保存');
      return true;
    }catch(e){
      NH.done('保存失败：'+e.message);
      return false;
    }finally{ PERSIST_PENDING=null; }
  })();
  return PERSIST_PENDING;
}


async function saveLrc(silent, force){
  if(!NH.S || NH.VIEW_MODE!=='lrc' || (NH.LRC_REPLACING && !NH.LRC_FLUSHING)) return false;
  const song=NH.S;
  // 等前一次写入结束，再读取当前表格，避免旧内容后写覆盖新内容。
  while(NH.SAVE_PENDING){
    await NH.SAVE_PENDING;
    if(NH.S!==song || NH.VIEW_MODE!=='lrc' || NH.LRC_REPLACING) return false;
  }
  if(NH.LRC_CONFLICT && !force) return false;
  if(!NH.EDIRTY && !force) return true;
  clearTimeout(NH.SAVE_T);
  const revision=NH.EDIT_REVISION;
  const h=document.getElementById('savehint');
  NH.editor.beginSave((async()=>{
    try{
      const body={action:'save_rows', uid:song.uid, version:NH.LRC_VERSION,
                  rows:NH.lrcPayload()};
      const r=await NH.api('/api/lrc',body);
      if(r && r.conflict){
        NH.editor.setConflict(true);
        if(h){ h.textContent='服务端歌词已更新'; h.className='savehint dirty'; }
        return false;
      }
      if(!r.ok) throw new Error(r.error||'保存失败');
      if(r.skipped){
        if(h){ h.textContent='没有歌词内容，未写入'; h.className='savehint dirty'; }
        if(!silent) NH.done('没有歌词内容，未写入；要禁用请用“删除歌词”');
        return false;
      }
      NH.editor.setConflict(false);
      if(r.version) NH.LRC_VERSION=r.version;
      if(NH.EDIT_REVISION===revision){
        NH.mergeSavedIds(r.ids);
        NH.editor.setDirty(false);
        if(h){ h.textContent=r.refresh_ok===false
          ? '已保存，但曲库刷新失败；重启后仍以磁盘为准'
          : `已保存 ${new Date().toLocaleTimeString().slice(0,8)}`;
          h.className=r.refresh_ok===false?'savehint dirty':'savehint ok'; }
      }
      return true;
    }catch(e){
      if(h){ h.textContent='保存失败'; h.className='savehint dirty'; }
      if(!silent) NH.done('保存失败：'+e.message);
      return false;
    }
  })());
  try{ return await NH.SAVE_PENDING; }
  finally{ NH.editor.endSave(); }
}

async function reloadLrcFromServer(refresh){
  clearTimeout(NH.SAVE_T);
  NH.editor.setDirty(false);
  NH.editor.setConflict(false);
  if(refresh && NH.VIEW_MODE==='lrc'){
    try{ return await NH.openLrcEditor(true,{discardDraft:true}); }
    catch(e){ NH.done('重新加载歌词失败：'+e.message); return false; }
  }
  return true;
}

async function overwriteLrc(){
  const song=NH.S;
  if(!song) return false;
  const d=await NH.api('/api/lrc',{action:'load', uid:song.uid});
  if(!d.ok){ NH.done('读取最新歌词失败：'+(d.error||'未知错误')); return false; }
  if(NH.S!==song) return false;
  const snap=await NH.api('/api/lrc',{action:'snapshot', uid:song.uid, reason:'overwrite'});
  if(!snap.ok){ NH.done('无法创建快照，已取消覆盖'); return false; }
  if(NH.S!==song) return false;
  NH.LRC_VERSION=d.version||null;
  NH.editor.setConflict(false);
  NH.editor.setDirty(true);
  const ok=await saveLrc(true,true);
  if(ok && !NH.EDIRTY) return true;
  NH.done('用本地覆盖失败，草稿仍保留');
  return false;
}

let CONFLICT_DIALOG=null;
async function resolveLrcConflict(refresh=true){
  if(CONFLICT_DIALOG) return await CONFLICT_DIALOG;
  CONFLICT_DIALOG=(async()=>{
    const action=await NH.uiLrcConflict();
    if(action==='reload') return await reloadLrcFromServer(refresh);
    if(action===true) return await overwriteLrc();
    return false;
  })();
  try{ return await CONFLICT_DIALOG; }
  finally{ CONFLICT_DIALOG=null; }
}

async function flushLrc(){
  if(NH.LRC_CONFLICT) return await resolveLrcConflict(false);
  if(!NH.EDIRTY && !NH.SAVE_PENDING) return true;
  if(await saveLrc(true) && !NH.EDIRTY) return true;
  if(NH.LRC_CONFLICT) return await resolveLrcConflict(false);
  NH.done('歌词保存失败，当前编辑已保留，请重试');
  return false;
}

Object.assign(NH, {persistCurrentLyrics, saveLrc, reloadLrcFromServer, overwriteLrc, resolveLrcConflict, flushLrc});
})();
