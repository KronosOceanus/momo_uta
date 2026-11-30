// V2 row helpers. Editing operations mutate the supplied row objects in place.
const META_TAG_RE = /^\[(ar|al|ti|au|by|offset|length|re|ve|la|id|tool):/i;
const META_CREDIT_RE = /^(?:作詞|作词|作曲|編曲|编曲|訳詞|訳词|制作|製作|演唱|歌|Lyrics|Composer|Arranger|Producer|Composed|Produced)\s*(?:by\s*)?[:：]/i;

export function lrcFmt(t) {
  if (t == null) return '';
  const minutes = Math.floor(t / 60);
  const seconds = t - minutes * 60;
  return `${String(minutes).padStart(2, '0')}:${seconds.toFixed(2).padStart(5, '0')}`;
}

export function lrcParse(value) {
  const match = /^(\d+):(\d+(?:\.\d+)?)$/.exec((value || '').trim());
  if (!match) return null;
  return Math.round((+match[1] * 60 + +match[2]) * 100) / 100;
}

function randomId(prefix) {
  const bytes = new Uint8Array(4);
  const crypto = globalThis.crypto;
  if (crypto?.getRandomValues) {
    crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256);
  }
  return prefix + Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
}

export function newLid() {
  return randomId('l_');
}

export function newRowId() {
  return randomId('r_');
}

export function rowKind(text) {
  const trimmed = (text || '').trim();
  if (!trimmed) return 'blank';
  if (META_TAG_RE.test(trimmed) || META_CREDIT_RE.test(trimmed)) return 'metadata';
  return 'lyric';
}

export function sliceTokens(row, start, end, shift = 0) {
  return (row.tokens || [])
    .filter(token => token.start >= start && token.end <= end)
    .map(token => ({...token, start: token.start + shift, end: token.end + shift}));
}

export function ensureLid(row) {
  if (!row.lid) row.lid = newLid();
  return row.lid;
}

export function splitRow(row, pos) {
  const text = row.text || '';
  const left = text.slice(0, pos);
  const right = text.slice(pos);
  const leftTokens = sliceTokens(row, 0, pos);
  const rightTokens = sliceTokens(row, pos, text.length, -pos);
  ensureLid(row);
  let rightLid = newLid();
  let rightTime = null;
  let rightTrans = '';
  if (!left.trim() && right.trim()) {
    rightLid = row.lid;
    rightTime = row.t;
    rightTrans = row.trans || '';
    row.lid = newLid();
    row.t = null;
    row.trans = '';
  }
  row.text = left;
  row.tokens = leftTokens;
  row.kind = rowKind(left);
  return {
    id: newRowId(), kind: rowKind(right), t: rightTime, text: right,
    trans: rightTrans, lid: rightLid, tokens: rightTokens,
  };
}

export function mergeRows(prev, cur) {
  const prevText = prev.text || '';
  const curText = cur.text || '';
  const lid = !prevText.trim() && curText.trim() && cur.lid ? cur.lid : ensureLid(prev);
  const offset = prevText.length;
  prev.text = prevText + curText;
  prev.kind = rowKind(prev.text);
  if (prev.t == null && cur.t != null) prev.t = cur.t;
  prev.lid = lid;
  prev.tokens = [
    ...(prev.tokens || []),
    ...(cur.tokens || []).map(token => ({
      ...token, start: token.start + offset, end: token.end + offset,
    })),
  ];
}

export function editorRowIndex(line, rows) {
  if (!line || !Array.isArray(rows) || !rows.length) return 0;
  if (line.lid) {
    const byLid = rows.findIndex(row => row && row.lid === line.lid);
    if (byLid >= 0) return byLid;
  }
  if (line.t != null) {
    let bestIndex = 0;
    let bestDistance = Infinity;
    rows.forEach((row, i) => {
      if (row?.t == null) return;
      const distance = Math.abs(+row.t - +line.t);
      if (distance < bestDistance) {
        bestDistance = distance;
        bestIndex = i;
      }
    });
    return bestIndex;
  }
  return 0;
}

export function retokenizeRow(row, nextText) {
  const oldText = row.text || '';
  if (oldText === nextText) return;
  const wasBlank = !oldText.trim();
  const isBlank = !nextText.trim();
  const kind = isBlank ? 'blank' : rowKind(nextText);
  if (wasBlank || isBlank) {
    // A blank transition invalidates the old content identity, tokens, and translation.
    row.text = nextText;
    row.kind = kind;
    row.lid = kind === 'blank' ? null : newLid();
    row.tokens = [];
    row.trans = '';
    return;
  }

  ensureLid(row);
  const tokens = Array.isArray(row.tokens) ? row.tokens : [];
  // Token spans and JS string offsets both count UTF-16 code units.
  let prefix = 0;
  while (prefix < oldText.length && prefix < nextText.length && oldText[prefix] === nextText[prefix]) {
    prefix++;
  }
  let suffix = 0;
  while (suffix < oldText.length - prefix && suffix < nextText.length - prefix &&
         oldText[oldText.length - 1 - suffix] === nextText[nextText.length - 1 - suffix]) {
    suffix++;
  }
  const changedEnd = oldText.length - suffix;
  const shift = nextText.length - oldText.length;
  row.text = nextText;
  row.kind = kind;
  row.tokens = tokens.flatMap(token => {
    if (token.end <= prefix) return [token];
    if (token.start >= changedEnd) {
      return [{...token, start: token.start + shift, end: token.end + shift}];
    }
    return [];
  });
}

function neighborTime(rows, start, step) {
  const first = step < 0 ? Math.min(start, rows.length - 1) : Math.max(start, 0);
  for (let i = first; i >= 0 && i < rows.length; i += step) {
    const t = rows[i]?.t;
    if (t != null) return t;
  }
  return null;
}

export function timeFitsRow(rows, i, t) {
  if (t == null) return true;
  const prev = neighborTime(rows, i - 1, -1);
  const next = neighborTime(rows, i + 1, 1);
  return (prev === null || prev <= t) && (next === null || t <= next);
}

export function timeFitsInsert(rows, at, insertedRows) {
  const prev = neighborTime(rows, at - 1, -1);
  const next = neighborTime(rows, at, 1);
  const times = (insertedRows || []).map(row => row.t).filter(t => t != null).sort((a, b) => a - b);
  if (!times.length) return true;
  return !((prev != null && times[0] < prev) || (next != null && times[times.length - 1] > next));
}

export function lrcText(rows) {
  return rows.map(row => {
    const stamp = lrcFmt(row.t);
    return `${stamp ? `[${stamp}]` : ''}${row.text || ''}`;
  }).join('\n') + '\n';
}

export function mergeSavedIds(rows, ids) {
  if (!Array.isArray(ids)) return;
  for (const item of ids) {
    const row = rows[+item.i];
    if (!row || (row.text || '') !== (item.text || '')) continue;
    if (item.lid) row.lid = item.lid;
    if (Array.isArray(item.tokens)) row.tokens = item.tokens;
  }
}

export function lrcPayload(rows) {
  return rows.map(source => {
    const row = {
      id: source.id || newRowId(), kind: source.kind || rowKind(source.text),
      t: source.t, text: source.text || '', trans: source.trans || '',
    };
    if (source.lid) row.lid = source.lid;
    if (Array.isArray(source.tokens) && source.tokens.length) {
      row.tokens = source.tokens.map(token => ({...token}));
    }
    return row;
  });
}
