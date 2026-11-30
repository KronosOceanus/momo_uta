export function createViewWorkflows({
  session, viewMode, viewedSong, isReplacing, beforeLeave, finishLeave, clearToast,
  loadDocument, playingUid, loadSource, playFromStart, confirm, api, done, flash,
  refreshLibrary, setVersion, cancelRematch, syncModes,
}) {
  let loading = null;
  const isLoadTransitioning = () => loading !== null;
  async function switchViewedSong(ref, autoplay = false, nextMode, {rematchOwner} = {}) {
    if (isReplacing()) return false;
    const request = loading = session.begin('load');
    cancelRematch(rematchOwner);
    clearToast();
    syncModes();
    const editing = viewMode() === 'lrc';
    const finish = () => {
      if (editing && session.isCurrent('load', request)) finishLeave();
    };
    try {
      if (editing && !await beforeLeave()) return false;
      if (!session.isCurrent('load', request)) return false;
      return await loadDocument(ref, nextMode, request, song => {
        finish();
        if (autoplay || playingUid() === null) loadSource(song);
        if (autoplay) playFromStart(song);
      });
    } finally {
      if (loading === request) {
        loading = null;
        syncModes();
      }
      finish();
    }
  }

  async function resetReading() {
    const song = viewedSong();
    if (!song) return;
    const {uid, version} = song;
    const request = session.current('load');
    const isCurrent = () => session.isCurrent('load', request) && viewedSong() === song;
    if (!await confirm('恢复默认标注？', '当前读音和标注会丢失，且无法撤销。', true)) return;
    if (!isCurrent() || viewMode() === 'lrc') return;
    const result = await api('/api/pl', {action:'edit_clear', uid, version});
    if (!isCurrent()) return;
    if (result?.ok === false) {
      done(result.error || '歌曲已不可用');
      await refreshLibrary();
      return;
    }
    setVersion(result?.version);
    flash('已恢复默认标注');
    await switchViewedSong(uid);
  }

  function returnToPlaying() {
    const uid = playingUid();
    if (uid != null) return switchViewedSong(uid);
  }

  return {switchViewedSong, resetReading, returnToPlaying, isLoadTransitioning};
}

export function createSaveWorkflows({viewMode, flushDraft, isDirty, hasConflict, saveOpen}) {
  async function prepareShutdown() {
    try {
      if (viewMode() === 'lrc' && !await flushDraft()) return false;
      if (isDirty()) return false;
      await saveOpen();
      return true;
    } catch (_) {
      return false;
    }
  }

  async function prepareBackgroundFlush() {
    try {
      if (hasConflict()) return false;
      return viewMode() !== 'lrc' || await flushDraft();
    } catch (_) {
      return false;
    }
  }

  return {prepareShutdown, prepareBackgroundFlush};
}
