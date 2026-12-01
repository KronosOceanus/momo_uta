// Playlist data, selection, and persistence.
export function createLibrary({
  api, waitJob, reportClientError, busy, done, flash, toast, isRebuildBlocked,
}, library = {}) {
  const BUSY_RETRY_MS = 5000;
  const AUTO_REBUILD_MS = 8000;
  Object.assign(library, {
    items: [], lists: Object.freeze([]), selected: new Set(), selectedList: null,
    anchor: null, open: new Set(), rebuilding: false,
  });
  let songSummaries = Object.freeze([]);
  const listeners = new Set();

  function setLists(lists, {notify = true} = {}) {
    library.lists = Object.freeze(lists.map(group => Object.freeze({...group,
      items: Object.freeze(group.items.map(item => Object.freeze({...item}))),
    })));
    library.items = library.lists.flatMap(group => group.items);
    songSummaries = Object.freeze(library.items.map(({uid, title, orig, stem, file}) =>
      Object.freeze({uid, title, orig, stem, file})));
    if (!notify) return;
    for (const listener of listeners) {
      try {
        listener();
      } catch (error) {
        reportClientError('library_view', error.message, error.stack);
      }
    }
  }

  async function refresh() {
    const result = await api('/api/pl');
    if (result.open?.length) library.open = new Set(result.open);
    setLists(result.lists || result);
    if (result.auto_rebuild) scheduleAutoRebuild();
  }

  function scheduleAutoRebuild() {
    if (library.rebuilding) return;
    library.rebuilding = true;
    const run = async () => {
      if (isRebuildBlocked()) {
        setTimeout(run, BUSY_RETRY_MS);
        return;
      }
      busy('发现缺失歌曲，正在重建索引…');
      try {
        const job = await api('/api/jobs', {kind:'rebuild'});
        const status = await waitJob(job.id);
        if (status.state === 'failed') throw new Error(status.error || '重建失败');
        await refresh();
        const recovered = status.result?.recovered;
        flash(recovered > 0 ? `索引已重建，找回 ${recovered} 首` : '索引已重建，仍有缺失歌曲');
      } catch (error) {
        done('重建索引失败：' + error.message);
      }
    };
    setTimeout(run, AUTO_REBUILD_MS);
  }

  function applyLists(result) {
    if (result?.lists) setLists(result.lists);
  }

  function findSong(uid) {
    const key = String(uid);
    const matches = item => String(item.uid) === key;
    for (const group of library.lists) {
      const item = group.items.find(matches);
      if (item) return {...item};
    }
    const item = library.items.find(matches);
    return item ? {...item} : null;
  }

  function songOrderUids(currentUid) {
    const hasSong = group => group.items.some(item => String(item.uid) === currentUid);
    const group = library.lists.find(group => group.id === library.selectedList && hasSong(group))
      || library.lists.find(hasSong);
    const items = group ? group.items : library.items;
    return [...new Set(items.map(item => String(item.uid)).filter(Boolean))];
  }

  const isSelected = (lid, uid) => library.selectedList === lid && library.selected.has(uid);

  function clearSelection() {
    library.selected.clear();
    library.selectedList = null;
    library.anchor = null;
  }

  function setAnchor(lid, uid) {
    clearSelection();
    library.selectedList = lid;
    library.anchor = uid;
  }

  function ensureSelected(lid, uid) {
    if (!isSelected(lid, uid)) {
      setAnchor(lid, uid);
      library.selected.add(uid);
    }
    return [...library.selected];
  }

  function toggleSelected(lid, uid) {
    if (library.selectedList !== lid) setAnchor(lid, uid);
    if (library.selected.has(uid)) library.selected.delete(uid);
    else library.selected.add(uid);
    library.anchor = uid;
  }

  function selectRange(lid, uid, visibleUids) {
    if (library.selectedList !== lid) setAnchor(lid, null);
    const end = visibleUids.indexOf(uid);
    if (end < 0) return false;
    const index = visibleUids.indexOf(library.anchor);
    const start = index < 0 ? end : index;
    library.selected = new Set(visibleUids.slice(Math.min(start, end), Math.max(start, end) + 1));
    if (!library.anchor) library.anchor = uid;
    return true;
  }

  function saveOpen() {
    return api('/api/pl', {action:'ui_open', ids:[...library.open]})
      .catch(error => reportClientError('ui_open', error.message));
  }

  function toggleOpen(lid) {
    if (library.open.has(lid)) library.open.delete(lid);
    else library.open.add(lid);
    void saveOpen();
  }

  let initialLoad;
  function init() {
    if (!initialLoad) {
      initialLoad = refresh().catch(async () => {
        await new Promise(resolve => setTimeout(resolve, 600));
        await refresh().catch(error => {
          toast('加载歌单失败：' + error.message);
          reportClientError('load_lib', error.message, error.stack);
        });
      });
    }
    return initialLoad;
  }

  function setSongHasLyric(uid, has) {
    const key = String(uid);
    const value = Boolean(has);
    let changed = false;
    const lists = library.lists.map(group => ({...group,
      items: group.items.map(item => {
        if (String(item.uid) !== key || item.has_lyric === value) return item;
        changed = true;
        return {...item, has_lyric: value};
      }),
    }));
    if (changed) setLists(lists, {notify: false});
  }

  const updatePlaylist = body => api('/api/pl', body);
  return Object.freeze({
    init, refresh, saveOpen, applyLists, findSong, songOrderUids, setSongHasLyric,
    updatePlaylist,
    listSongs: () => songSummaries, playlists: () => library.lists,
    subscribeLists(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    isOpen: lid => library.open.has(lid), toggleOpen,
    isSelected, clearSelection, setAnchor, ensureSelected, toggleSelected, selectRange,
    removeSelected(lid, uid) { if (library.selectedList === lid) library.selected.delete(uid); },
  });
}
