import {isMetaLine} from './timeline.js';

const SIDE_MODES = ['rm', 'ky'];
const lineNumber = index => String(index + 1).padStart(2, '0');
const songTitle = song => song.title + (song.artist ? ' · '+song.artist : '');
function translationHtml(translation){
  return translation ? `<div class="lntrans">${String(translation).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')}</div>` : '';
}

export function createReader({
  document, viewport, playingUid, lines, currentLine, selectLine, playLine,
  creditHtml, escapeHtml, lock, openRematchMenu, cancelRematch, syncModes, editReading, applyReadingEdit,
}){
  const get = id => document.getElementById(id);
  let sideMode = 'rm';
  let mounted = false;
  // This view lives for the whole page; calling mount again does not bind twice.
  function mount(){
    if(mounted) return;
    mounted = true;
    for(const mode of SIDE_MODES){
      get('t-'+mode).onclick = () => {
        sideMode = mode;
        for(const option of SIDE_MODES) get('t-'+option).classList.toggle('on', mode === option);
        renderSide();
      };
    }
    get('rem').onclick = () => openRematchMenu();
    document.addEventListener('keydown', event => {
      if(event.key==='Escape') cancelRematch();
    });
  }

  function bindLineActions(elements){
    elements.forEach(el => {
      const n = +el.dataset.n;
      el.onclick = e => { if(e.detail > 1) return; selectLine(n); };
      el.ondblclick = () => playLine(n);
    });
  }
  function render({song, lines: rows, credits}){
    if(String(playingUid()) !== String(song.uid)){
      document.querySelectorAll('.ln.on,.ln2.on').forEach(el => el.classList.remove('on'));
    }
    const lyrics = get('lyr');
    get('vtitle').textContent = songTitle(song);
    lyrics.innerHTML = creditHtml(credits) + rows.map((row, index) =>
      `<div class="ln" data-n="${index}" data-lid="${escapeHtml(row.lid || '')}">${lineHtml(index, row)}</div>`
    ).join('');
    bindLineActions(lyrics.querySelectorAll('.ln'));
    renderSide(rows);
  }
  function lineHtml(index, row){
    return `<span class="tx">${lineNumber(index)}</span> ${row.ruby}${translationHtml(row.trans)}`;
  }
  function renderSide(rows = lines()){
    const col = get('rmcol');
    col.innerHTML = rows.map((row, index) => `<div class="ln2" data-n="${index}">
      <span class="tx">${lineNumber(index)}</span>${(sideMode==='rm' ? (row.rmH || row.rm) : (row.kyH || row.ky)) || ''}</div>`).join('');
    const elements = col.querySelectorAll('.ln2');
    bindLineActions(elements);
    const index = currentLine();
    if(index >= 0) paintSide(elements, index, rows[index]);
  }
  function paintSide(elements, index, row){
    const meta = isMetaLine(row);
    elements.forEach((el, i) => el.classList.toggle('on', i===index && !meta));
    if(!meta) elements[index]?.scrollIntoView({block:'center'});
  }
  function paint2(index){ paintSide(get('rmcol').querySelectorAll('.ln2'), index, lines()[index]); }

  function showPendingSong(song){
    get('vtitle').textContent = songTitle(song);
    get('rmcol').innerHTML = '';
  }
  function clearLyrics(){ get('lyr').innerHTML = ''; }
  function showOffset(offset){ get('offval').textContent = offset.toFixed(2)+'s'; }
  let dismissCandidates;
  function clearMenus(){
    dismissCandidates?.();
    document.querySelectorAll('.menu').forEach(menu => {
      if(menu.id!=='uiprompt' && menu.id!=='uiconfirm') menu.remove();
    });
  }
  function lockRematch(on){ lock(get('rem'), on); syncModes(); }

  const SOURCE_LABELS = Object.freeze({netease:'网易云', qq:'QQ 音乐'});
  const SOURCE_ORDER = Object.freeze(['netease', 'qq']);
  const sourceLabel = source => SOURCE_LABELS[source] || '';
  const sourceFailure = source => {
    if(!sourceLabel(source?.name) || !source?.status || source.status==='ok' || source.status==='no_match') return '';
    if(!['timeout', 'network_error', 'bad_response'].includes(source.status)) return '';
    const reason = source.status==='timeout' ? '超时' : '搜索失败';
    return `${sourceLabel(source.name)}${reason}`;
  };
  function showRematchCandidates(candidates, choose, onDismiss, sources = []){
    dismissCandidates?.();
    const box = document.createElement('div');
    let closed = false;
    function close(){
      if(closed) return;
      closed = true;
      dismissCandidates = undefined;
      box.remove();
    }
    dismissCandidates = () => { close(); onDismiss(); };
    box.className = 'menu rematch-menu';
    box.innerHTML = '<div class="rematch-hint">选一个（分数越高越可能是同一版）· 候选来自网络，不读本地缓存</div>';
    const knownCandidates = SOURCE_ORDER.flatMap(source => {
      const rows = candidates.filter(candidate => candidate.source===source);
      return rows.length ? [{source, rows}] : [];
    });
    knownCandidates.forEach(({source, rows}) => {
      const heading = document.createElement('div');
      heading.className = 'rematch-source';
      heading.textContent = sourceLabel(source);
      box.appendChild(heading);
      rows.forEach(candidate => {
        const button = document.createElement('button');
        const mm = Math.floor(candidate.duration / 60);
        const ss = String(Math.round(candidate.duration % 60)).padStart(2, '0');
        const delta = candidate.delta == null ? '' : (candidate.delta >= 0 ? '+' : '')+candidate.delta+'s';
        button.innerHTML = `${escapeHtml(candidate.name)} · ${escapeHtml(candidate.artist)} · ${mm}:${ss} ${escapeHtml(delta)} · ${escapeHtml(candidate.score)}`;
        if(!candidate.id) button.style.opacity = '.6';
        button.onclick = event => {
          event.stopPropagation();
          if(closed) return;
          close();
          return choose(candidate);
        };
        box.appendChild(button);
      });
    });
    (sources || []).filter(source => sourceFailure(source)).forEach(source => {
      const notice = document.createElement('div');
      notice.className = 'rematch-failure';
      notice.textContent = `${sourceFailure(source)}，结果可能不完整`;
      box.appendChild(notice);
    });
    document.body.appendChild(box);
    const anchor = get('rem').getBoundingClientRect();
    const {width, height} = viewport();
    const margin = 12;
    const bw = box.offsetWidth || 420, bh = box.offsetHeight || 200;
    const left = Math.max(margin, Math.min(anchor.left, width-bw-margin));
    const below = Math.max(0, height-margin-anchor.bottom-6);
    const above = Math.max(0, anchor.top-margin-6);
    const openBelow = below >= above;
    const space = openBelow ? below : above;
    const visibleHeight = Math.min(bh, space);
    box.style.maxHeight = `${space}px`;
    let top = openBelow ? anchor.bottom+6 : anchor.top-visibleHeight-6;
    top = Math.max(margin, Math.min(top, height-margin-visibleHeight));
    box.style.left = left+'px';
    box.style.top = top+'px';
    return close;
  }

  function doEdit(word, reading){
    const lineEl = word.closest('.ln');
    if(!lineEl) return;
    const line = +lineEl.dataset.n;
    return editReading({line, lid:lineEl.dataset.lid, start:+word.dataset.start, reading}, applied => {
      paintEdit(applied);
      flashAt(applied.index, word.dataset.base);
    });
  }
  function flashWord(el){
    el.classList.add('flash');
    setTimeout(() => el.classList.remove('flash'), 1400);
  }
  function flashAt(index, word){
    const lineEl = get('lyr').querySelectorAll('.ln')[index];
    if(lineEl){
      lineEl.querySelectorAll('[data-base]').forEach(el => { if(el.dataset.base === word) flashWord(el); });
    }
    const sideRow = get('rmcol').querySelectorAll('.ln2')[index];
    if(sideRow){
      let hit = false;
      sideRow.querySelectorAll('.w').forEach(el => {
        if(el.dataset.base === word){ hit = true; flashWord(el); }
      });
      if(!hit) flashWord(sideRow);
    }
  }
  function paintEdit({index, row}){
    const el = get('lyr').querySelectorAll('.ln')[index];
    if(!el) return;
    el.innerHTML = lineHtml(index, row);
    renderSide();
  }
  function applyEdit(data){
    const applied = applyReadingEdit(data);
    if(applied) paintEdit(applied);
  }

  return Object.freeze({
    mount, render, renderSide, paint2, doEdit, flashAt, applyEdit,
    showPendingSong, clearLyrics, showOffset, clearMenus, lockRematch, showRematchCandidates,
  });
}
