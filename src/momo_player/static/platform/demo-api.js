const REQUEST_EVENT = 'momo:request-demo-api';
const GLOBAL_NAME = '__MOMO_DEMO_API__';
const normalize = value => String(value || '').normalize('NFC');

// Keep owner state behind the ports: the injected script only gets scalar queries
// and commands. In particular, polling never clones a song or lyrics document.
export function createDemoApi({
  libraryItems, viewedSongUid, viewMatching, viewLines, isMetaLine, lineT, idxAt,
  readerLineTime, loopRow, load, currentSongTime, seek, play, pause,
}) {
  return Object.freeze({
    isReady: () => !!libraryItems()?.length,

    chooseSongUid(fragment) {
      const items = libraryItems();
      if (!items?.length) return null;
      const needle = normalize(fragment);
      const song = items.find(item =>
        [item.title, item.orig, item.stem, item.file].some(text => normalize(text).includes(needle))
      ) || items[0];
      return song.uid == null ? null : String(song.uid);
    },

    isSongReady(uid) {
      const viewed = viewedSongUid();
      return viewed != null && String(viewed) === String(uid) && !viewMatching();
    },

    secondLyricIndex() {
      const rows = viewLines();
      let foundFirst = false;
      for (let i = 0; i < (rows?.length || 0); i++) {
        const row = rows[i];
        if (!row || isMetaLine(row) || lineT(row) === null) continue;
        if (foundFirst) return i;
        foundFirst = true;
      }
      return -1;
    },

    currentLyricIndex: () => idxAt(currentSongTime()),
    readerLineTime: i => readerLineTime(i) ?? null,
    loopRow: () => loopRow(),
    currentSongTime: () => currentSongTime(),
    async load(uid) { await load(uid); },
    async seek(time) { await seek(time); },
    async play() { await play(); },
    pause() { pause(); },
  });
}

// Only the --demo bootstrap requests this bridge. The host's MomoApp contract
// is independent, and the regular page never has to publish a demo global.
export function installDemoApi(create, target = window) {
  target.addEventListener(REQUEST_EVENT, () => {
    Object.defineProperty(target, GLOBAL_NAME, {value: create()});
  }, {once: true});
}
