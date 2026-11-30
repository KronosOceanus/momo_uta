/* 播放层事件绑定：从 30-playback 拆出，由 NH.playback.init 调用 */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});

function bindAudioState(){
  NH.au.onloadedmetadata=()=>{
    if(!NH.S || String(NH.PLAYING_UID)!==String(NH.S.uid)) return;
    if(!NH.LINES.length) return;
    const last=NH.LINES[NH.LINES.length-1].t;
    const sourceDur=NH.playback.duration();
    if(sourceDur && last>0 && last/sourceDur<0.7){
      document.getElementById('ttl').textContent += `　⚠ 歌词只覆盖到 ${Math.round(last/sourceDur*100)}%`;
    }
  };
  NH.au.ontimeupdate=()=>{
    if(!NH.S || String(NH.PLAYING_UID) !== String(NH.S.uid)) return;
    const t=NH.playback.currentSongTime();
    const i=NH.idxAt(t);
    if(i>=0){
      const el=NH.VIEW_MODE==='lrc' ? document.querySelector(`.lerow[data-i="${i}"]`)
                       : document.querySelectorAll('.ln')[i];
      const lit=NH.VIEW_MODE==='lrc' ? (el && el.classList.contains('cur'))
                        : (el && el.classList.contains('on'));
      if(i!==NH.CUR || !lit) NH.highlight(i);
    }
  };
}

function bindMainControls(){
  document.getElementById('start').onclick=()=>{ if(!NH.S) return; NH.commitAudio(); NH.playFromStart(); };
  document.getElementById('play2').addEventListener('pointerdown', e=>{
    if(e.pointerType==='mouse' || e.pointerType==='touch'){
      e.preventDefault();
      NH.togglePlayPause();
    }
  });
  ['play','pause','emptied','loadstart','ended','waiting'].forEach(ev=>NH.au.addEventListener(ev, NH.syncPlayBtn));
  NH.au.addEventListener('error', ()=>{
    const song=NH.PLAY_ITEM;
    if(!song || NH.PLAYING_UID===null || NH.PLAYING_UID===undefined) return;
    NH.reportClientError?.('audio_error',
      `uid=${song.uid} speed=${NH.RATE || 1}`, '', {uid:song.uid});
    NH.done(NH.au.lastError || '音频读取失败，请重试');
    NH.syncPlayBtn();
    NH.paintTransport();
  });
  ['pause','seeked','loadedmetadata'].forEach(ev=>NH.au.addEventListener(ev, ()=>{ if(typeof NH.WAVE!=='undefined' && NH.WAVE && NH.VIEW_MODE==='lrc') NH.drawWave(); }));
  NH.au.addEventListener('play', NH.syncPlayBtn); NH.au.addEventListener('pause', NH.syncPlayBtn);
}

NH.playback = NH.playback || {};
NH.LOOP_ROW = -1;
NH.playback.bindEvents = () => { bindAudioState(); bindMainControls(); };
})();
