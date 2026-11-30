const META_CREDIT_RE = /^(?:作詞|作词|作曲|編曲|编曲|訳詞|訳词|制作|製作|演唱|歌|Lyrics|Composer|Arranger|Producer|Composed|Produced)\s*(?:by\s*)?[:：]/i;

export function lineT(row, offset = 0) {
  return row?.t == null ? null : row.t + offset;
}

export function isMetaLine(row) {
  return !row || row.kind === 'metadata' || row.meta || META_CREDIT_RE.test((row.text || '').trim());
}

export function playableTime(row, offset) {
  const t = lineT(row, offset);
  return !Number.isFinite(t) || row.kind === 'blank' || isMetaLine(row) ? null : t;
}

export function idxAt(rows, t, offset = 0) {
  let index = -1;
  let latest = -Infinity;
  for (let i = 0; i < rows.length; i++) {
    const time = playableTime(rows[i], offset);
    if (time !== null && time <= t && time >= latest) {
      index = i;
      latest = time;
    }
  }
  return index;
}

export function navItems(rows, offset = 0) {
  const items = [];
  rows.forEach((row, i) => {
    const t = playableTime(row, offset);
    if (t !== null) items.push({i, t});
  });
  return items.sort((a, b) => a.t - b.t || a.i - b.i);
}
