/* 查看歌曲、歌词及匹配。DOM 和切歌工作流由组合根接入。 */
function readonlyCopy(value){
  if(value === null || typeof value !== 'object') return value;
  if(Array.isArray(value)) return Object.freeze(value.map(readonlyCopy));
  return Object.freeze(Object.fromEntries(Object.entries(value).map(([key, item]) => [key, readonlyCopy(item)])));
}

export function createLyricsDocument({
  api, jobs = {}, dispatch, loadRequest, isLoadCurrent, invalidateWaveRequest,
  switchViewedSong, syncLyricMark, syncModes, clearWaveform, markViewing, showVocals,
  syncBackPlaying, paintTicks, renderLrcTable, render, showPendingSong, clearLyrics, showOffset,
  clearMenus, lockRematch, showRematchCandidates, isBusy, busy, done, flash, viewedDuration,
  refreshLibrary,
}, view = {}){
  // A fixture can supply the backing state directly. Production callers use the selectors and commands.
  Object.assign(view, {song:null, lines:[], credits:[], current:-1, mode:'normal', offset:0, noMatch:new Set()});
  // Cache read-only DTOs by revision so playback tick selectors do not copy lyrics.
  let songSource, songDto, linesSource, linesDto, creditsSource, creditsDto;
  function lines(){
    if(linesSource !== view.lines) linesDto = readonlyCopy(linesSource = view.lines);
    return linesDto;
  }
  function credits(){
    if(creditsSource !== view.credits) creditsDto = readonlyCopy(creditsSource = view.credits);
    return creditsDto;
  }
  function song(){
    if(songSource !== view.song){
      songSource = view.song;
      const source = songSource;
      if(!source){ songDto = source; return songDto; }
      const {lines: sourceLines, credits: sourceCredits, ...metadata} = source;
      const dto = {...readonlyCopy(metadata),
        get version(){ return source.version; },
        get offset(){ return source.offset; },
      };
      for(const [key, initial, read] of [['lines', sourceLines, lines], ['credits', sourceCredits, credits]]){
        if(initial !== undefined){
          Object.defineProperty(dto, key, {enumerable:true,
            get:() => view.song === source ? read() : readonlyCopy(source[key]),
          });
        }
      }
      songDto = Object.freeze(dto);
    }
    return songDto;
  }
  const mode = () => view.mode;
  const current = () => view.current;
  const offset = () => view.offset;
  function setMode(mode){ view.mode = mode; }
  function setCurrent(index){ view.current = index; }
  function setOffset(offset){
    view.offset = offset;
    if(view.song) view.song.offset = offset;
  }
  function setVersion(version){ if(view.song && version) view.song.version = version; }

  async function waitJob(id, onState, opts = {}){
    const timeoutMs = opts.timeoutMs == null ? (jobs.match_timeout_ms || 60000) : opts.timeoutMs;
    const deadline = Date.now() + Math.max(0, timeoutMs);
    for(;;){
      if(opts.isCurrent && !opts.isCurrent()) throw new Error('aborted');
      if(Date.now() >= deadline) throw new Error('timeout');
      const st = await api('/api/jobs/'+id);
      if(opts.isCurrent && !opts.isCurrent()) throw new Error('aborted');
      if(onState) onState(st);
      if(st.state==='done' || st.state==='failed' || st.state==='canceled') return st;
      if(Date.now() >= deadline) throw new Error('timeout');
      await new Promise(r => setTimeout(r, Math.min(jobs.poll_ms || 1000, Math.max(0, deadline-Date.now()))));
    }
  }

  function commitDocument(data, pending){
    // The API payload is JSON. Keep our own rows and never pass a mutable row to a port.
    view.lines = readonlyCopy(pending ? [] : data.lines || []);
    view.credits = readonlyCopy(pending ? [] : data.credits || []);
    view.song = {...data};
    if(data.lines) view.song.lines = view.lines;
    if(data.credits) view.song.credits = view.credits;
    linesSource = linesDto = view.lines;
    creditsSource = creditsDto = view.credits;
    view.current = -1;
  }

  async function loadDocument(ref, nextMode, request, onCommit){
    dispatch({type:'LOAD_START', idx:ref, request});
    syncModes();
    let data;
    try{
      data = await api('/api/song/'+encodeURIComponent(ref));
      if(!isLoadCurrent(request)) return false;
      syncLyricMark(data.uid, !!(data.lines && data.lines.length) && !data.disabled);
    }catch(e){
      if(isLoadCurrent(request)){
        dispatch({type:'LOAD_FAILED', idx:ref, request, error:e.message});
        syncModes();
        done('加载歌曲失败：'+e.message);
      }
      return false;
    }
    const changedSong = !view.song || String(view.song.uid) !== String(data.uid);
    if(changedSong) invalidateWaveRequest();
    if(changedSong || nextMode !== undefined){
      setMode(nextMode || 'normal');
      syncModes();
    }
    if(data.pending){                              // 没有歌词 → 先能播，再后台匹配
      const knownNoMatch = view.noMatch.has(String(data.uid));
      dispatch({type:'LOAD_PENDING', idx:data.uid, request});
      if(knownNoMatch){
        dispatch({type:'LOAD_FAILED', idx:data.uid, request, error:'no lyrics'});
      }else{
        dispatch({type:'MATCH_START', idx:data.uid, request});
      }
      syncModes();
      commitDocument(data, true);
      view.offset = data.offset || 0;
      showOffset(view.offset);
      clearWaveform();
      markViewing();
      showVocals(song());
      syncBackPlaying();
      paintTicks();
      syncModes();
      showPendingSong(song());
      onCommit(song());
      if(knownNoMatch){                             // 已确认没歌词：不再重跑匹配
        syncModes();
        clearLyrics();
        return true;
      }
      clearLyrics();
      busy('匹配歌词中…');
      let refreshed = null, jobId = null, matchError = null;
      try{
        const job = await api('/api/jobs', {kind:'match', uid:data.uid});
        jobId = job.id;
        const st = await waitJob(jobId, null, {isCurrent: () => isLoadCurrent(request)});
        if(!isLoadCurrent(request)) return false;
        if(st.state==='failed' || st.state==='canceled')
          throw new Error(st.error || (st.state==='canceled' ? '匹配已取消' : '匹配失败'));
        refreshed = await api('/api/song/'+encodeURIComponent(data.uid));
        if(!isLoadCurrent(request)) return false;
        if(!refreshed.pending) return switchViewedSong(data.uid, false, nextMode); // 只刷新歌词，不重绑音频
      }catch(e){
        if(!isLoadCurrent(request)) return false;
        matchError = e;
        try{ if(jobId) await api('/api/jobs/'+encodeURIComponent(jobId)+'/cancel', {}); }catch(_){}
      }
      if(!isLoadCurrent(request)) return false;
      if(matchError){
        const status = matchError.message==='timeout' ? 'timeout' : 'error';
        dispatch({type:'MATCH_FAILED', idx:data.uid, request, error:status});
        syncModes();
        clearLyrics();
        done(status==='timeout' ? '匹配超时，请重试' : '匹配失败，请重试');
        return true;
      }
      const status = refreshed?.match_status || data.match_status || 'no_match';
      if(status !== 'network_error') view.noMatch.add(String(data.uid));
      dispatch({type:'MATCH_FAILED', idx:data.uid, request, error:status});
      syncModes();
      clearLyrics();
      done(status==='network_error' ? '网络请求失败，暂未匹配到歌词'
        : status==='no_lyrics' ? '找到了候选，但没有可用歌词'
        : '这首歌没匹配到歌词，仍可播放');
      return true;
    }
    dispatch({type:'LOAD_READY', idx:data.uid, request});
    view.noMatch.delete(String(data.uid));
    commitDocument(data, false);
    markViewing();
    syncBackPlaying();
    paintTicks();
    render({song:song(), lines:lines(), credits:credits()});
    view.offset = data.offset || 0;
    showOffset(view.offset);
    syncModes();
    paintTicks();
    if(view.mode==='lrc') renderLrcTable();
    onCommit(song());
    showVocals(song());
    if(view.mode!=='lrc') clearWaveform();
    return true;
  }

  async function openRematchMenu(){
    if(!view.song || isBusy()) return;
    if(view.mode==='lrc' && !await switchViewedSong(view.song.uid, false, 'normal')) return;
    const selected = view.song;
    const request = loadRequest();
    const isCurrent = () => view.song === selected && view.mode!=='lrc' && isLoadCurrent(request);
    clearMenus();
    busy('匹配中…');
    lockRematch(true);
    let result;
    try{
      result = await api('/api/rematch', {action:'rematch', uid:selected.uid,
        duration:selected.duration || viewedDuration(selected.uid)});
    }catch(err){
      if(isCurrent()) done('匹配失败：'+err.message);
      lockRematch(false);
      return;
    }
    if(!isCurrent()){ lockRematch(false); return; }
    if(!result.candidates || !result.candidates.length){
      done(result.status==='network_error' ? '网络请求失败，请稍后重试'
        : result.status==='no_lyrics' ? '找到了候选，但没有可用歌词'
        : '没找到候选，可以试试手动导入 lrc');
      lockRematch(false);
      return;
    }
    flash(`找到 ${result.candidates.length} 个候选`);
    lockRematch(false);
    showRematchCandidates(result.candidates, async candidate => {
      if(!isCurrent()) return;
      if(!candidate.id){ flash('当前用的就是这条'); return; }
      busy('换歌词中…');
      try{
        const picked = await api('/api/pick', {action:'pick', uid:selected.uid, id:candidate.id,
          version:selected.version});
        if(!isCurrent()) return;
        if(!picked.ok){ done(picked.error || '换歌词失败'); return; }
        view.noMatch.delete(String(picked.uid || selected.uid));
        if(!await switchViewedSong(picked.uid || selected.uid)) return;
        refreshLibrary();
        flash(`已换成 ${candidate.name}（${picked.lines} 行歌词）`);
      }catch(err){ if(isCurrent()) done('换歌词失败：'+err.message); }
    }, isCurrent);
  }

  let persistPending = null;
  async function persistCurrentLyrics(){
    const selected = view.song, activeMode = view.mode;
    // 只处理歌词页（普通/振假名），不跟随当前播放歌曲。
    if(!selected || (activeMode!=='normal' && activeMode!=='kana')) return false;
    if(persistPending) return persistPending;
    const request = loadRequest();
    const isCurrent = () => view.song === selected && view.mode === activeMode && isLoadCurrent(request);
    const sameSong = () => view.song && String(view.song.uid) === String(selected.uid);
    persistPending = (async () => {
      try{
        const result = await api('/api/lrc', {action:'persist', uid:selected.uid, version:selected.version});
        if(!isCurrent()) return false;
        if(result.conflict){
          const ok = await switchViewedSong(selected.uid, false, activeMode);
          if(ok !== false && sameSong()) done('歌词已在别处保存，已重新加载');
          else if(ok === false) done('歌词已在别处保存，但重新加载失败');
          return false;
        }
        if(!result.ok) throw new Error(result.error || '保存失败');
        setVersion(result.version);
        if(result.already){
          done('歌词已是 nhlrc');
          return true;
        }
        const ok = await switchViewedSong(selected.uid, false, activeMode);
        if(sameSong()) done(ok === false ? '歌词已保存，但页面刷新失败' : '歌词已保存');
        return true;
      }catch(e){
        if(isCurrent()) done('保存失败：'+e.message);
        return false;
      }
    })();
    try{ return await persistPending; }finally{ persistPending = null; }
  }

  function applyReadingEdit(data){
    if(!view.song || (data.uid && String(data.uid) !== String(view.song.uid))) return null;
    let index = data.line;
    if(data.lid){
      index = view.lines.findIndex(row => row.lid === data.lid);
      if(index < 0){ done('歌词行已变化，请重新加载'); return null; }
    }
    setVersion(data.version);
    const row = view.lines[index];
    if(!row) return null;
    const edited = {...row, rm:data.rm, ky:data.ky, ruby:data.ruby};
    if(data.rmH) edited.rmH = data.rmH;
    if(data.kyH) edited.kyH = data.kyH;
    const updated = lines().slice();
    updated[index] = readonlyCopy(edited);
    view.lines = linesSource = linesDto = Object.freeze(updated);
    if(view.song.lines) view.song.lines = view.lines;
    return {index, row:updated[index]};
  }

  async function editReading({line, lid, start, reading}, onApplied){
    const selected = view.song;
    const request = loadRequest();
    if(!selected || view.mode==='lrc') return null;
    const isCurrent = () => view.song === selected && view.mode!=='lrc' && isLoadCurrent(request);
    try{
      const data = await api('/api/line', {uid:selected.uid, line, lid, start, reading, version:selected.version});
      if(!isCurrent()) return null;
      if(data.ok===false) throw new Error(data.error || '歌词行已变化');
      const applied = applyReadingEdit(data);
      if(applied) onApplied?.(applied);
      return applied;
    }catch(err){
      if(isCurrent()) done('改读音失败：'+err.message);
      return null;
    }
  }

  return Object.freeze({
    loadDocument, waitJob, setMode, setCurrent, setOffset, setVersion, openRematchMenu,
    persistCurrentLyrics, editReading, applyReadingEdit, song, lines, credits, mode, current, offset,
    snapshot: () => Object.freeze({song:view.song && Object.freeze({...song()}), lines:lines(), view:mode()}),
  });
}
