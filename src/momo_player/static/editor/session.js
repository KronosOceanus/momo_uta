/* 编辑器保存：save / flush / conflict / overwrite。draft 由编辑器视图的 saveDraft 提供。 */
export function createEditorSession({
  draft, currentSong, viewMode, api, done, uiLrcConflict, openLrcEditor, showSaveStatus,
}) {
  async function saveLrc(silent, force){
    const song=currentSong();
    if(!song || viewMode()!=='lrc' || (draft.isReplacing() && !draft.isFlushing())) return false;
    // 等前一次写入结束，再读取当前表格，避免旧内容后写覆盖新内容。
    while(draft.pendingSave()){
      await draft.pendingSave();
      if(currentSong()!==song || viewMode()!=='lrc' || draft.isReplacing()) return false;
    }
    if(draft.hasConflict() && !force) return false;
    if(!draft.isDirty() && !force) return true;
    draft.clearSaveTimer();
    const revision=draft.revision();
    const generation=draft.generation();
    const current=()=>currentSong()===song && draft.generation()===generation;
    const pending=(async()=>{
      try{
        const body={action:'save_rows', uid:song.uid, version:draft.baseVersion(),
                    rows:draft.lrcPayload()};
        const r=await api('/api/lrc',body);
        if(!current()) return false;
        if(r && r.conflict){
          draft.setConflict(true);
          showSaveStatus('服务端歌词已更新', 'dirty');
          return false;
        }
        if(!r.ok) throw new Error(r.error||'保存失败');
        if(r.skipped){
          showSaveStatus('没有歌词内容，未写入', 'dirty');
          if(!silent) done('没有歌词内容，未写入；要禁用请用“删除歌词”');
          return false;
        }
        draft.setConflict(false);
        if(r.version) draft.setBaseVersion(r.version);
        if(draft.revision()===revision){
          draft.mergeSavedIds(r.ids);
          draft.setDirty(false);
          if(r.refresh_ok===false) showSaveStatus('已保存，但曲库刷新失败；重启后仍以磁盘为准', 'dirty');
          else showSaveStatus(`已保存 ${new Date().toLocaleTimeString().slice(0,8)}`, 'ok');
        }
        return true;
      }catch(e){
        if(!current()) return false;
        showSaveStatus('保存失败', 'dirty');
        if(!silent) done('保存失败：'+e.message);
        return false;
      }
    })();
    draft.beginSave(pending);
    try{ return await pending; }
    finally{ draft.endSave(); }
  }

  async function reloadLrcFromServer(refresh){
    draft.clearSaveTimer();
    if(refresh && viewMode()==='lrc'){
      try{ return await openLrcEditor(true,{discardDraft:true}); }
      catch(e){ done('重新加载歌词失败：'+e.message); return false; }
    }
    draft.setDirty(false);
    draft.setConflict(false);
    return true;
  }

  function currentDraft(song){
    const generation=draft.generation();
    return () => currentSong()===song && viewMode()==='lrc' && draft.generation()===generation;
  }

  async function overwriteLrc(){
    const song=currentSong();
    const current=currentDraft(song);
    if(!song || !current()) return false;
    try{
      const d=await api('/api/lrc',{action:'load', uid:song.uid});
      if(!current()) return false;
      if(!d.ok){ done('读取最新歌词失败：'+(d.error||'未知错误')); return false; }
      const snap=await api('/api/lrc',{action:'snapshot', uid:song.uid, reason:'overwrite'});
      if(!current()) return false;
      if(!snap.ok){ done('无法创建快照，已取消覆盖'); return false; }
      draft.setBaseVersion(d.version||null);
      draft.setConflict(false);
      draft.setDirty(true);
      const ok=await saveLrc(true,true);
      if(!current()) return false;
      if(ok && !draft.isDirty()) return true;
    }catch(e){
      if(!current()) return false;
    }
    done('用本地覆盖失败，草稿仍保留');
    return false;
  }

  let conflictDialog=null;
  async function resolveLrcConflict(refresh=true){
    if(conflictDialog) return await conflictDialog;
    const current=currentDraft(currentSong());
    conflictDialog=(async()=>{
      const action=await uiLrcConflict();
      if(!current()) return false;
      if(action==='reload') return await reloadLrcFromServer(refresh);
      if(action===true) return await overwriteLrc();
      return false;
    })();
    try{ return await conflictDialog; }
    finally{ conflictDialog=null; }
  }

  async function flushLrc(){
    if(draft.hasConflict()) return await resolveLrcConflict(false);
    if(!draft.isDirty() && !draft.pendingSave()) return true;
    if(await saveLrc(true) && !draft.isDirty()) return true;
    if(draft.hasConflict()) return await resolveLrcConflict(false);
    done('歌词保存失败，当前编辑已保留，请重试');
    return false;
  }

  return {saveLrc, reloadLrcFromServer, overwriteLrc, resolveLrcConflict, flushLrc};
}
