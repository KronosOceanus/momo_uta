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

function bindMenus(){
  document.addEventListener('click', ev=>{
    if(!NH.closeValueMenu) return;
    const a=document.getElementById('keypick'), b=document.getElementById('speedpick');
    if((a && a.contains(ev.target)) || (b && b.contains(ev.target))) return;
    NH.closeValueMenu();
  });
  document.addEventListener('keydown', ev=>{ if(ev.key==='Escape') NH.closeValueMenu(); });
}

function bindRate(){
  document.getElementById('rate').oninput=e=>{
    const v=+e.target.value;
    const sp=document.getElementById('speedpick');
    if(sp) sp.textContent=NH.speedLabel(v);
    const rv=document.getElementById('rv');
    if(rv) rv.textContent=NH.speedLabel(v);
  };
  document.getElementById('rate').onchange=e=>NH.applySpeed(+e.target.value);
  const keyPick=document.getElementById('keypick');
  if(keyPick) keyPick.onclick=NH.openKeyPicker;
  const speedPick=document.getElementById('speedpick');
  if(speedPick) speedPick.onclick=NH.openSpeedPicker;
  NH.setKeyUI(0, false);
  NH.setSpeedUI(1, false);
}

function bindNav(){
  document.getElementById('prev').onclick=()=>NH.stepPlaying(-1);
  document.getElementById('next').onclick=()=>NH.stepPlaying(1);
}


function bindSongModes(){
  document.getElementById('prevSong').onclick=()=>NH.stepSong(-1);
  document.getElementById('nextSong').onclick=()=>NH.stepSong(1);
  document.getElementById('t-rm').onclick=e=>{NH.MODE='rm';e.target.classList.add('on');document.getElementById('t-ky').classList.remove('on');NH.renderSide();};
  document.getElementById('t-ky').onclick=e=>{NH.MODE='ky';e.target.classList.add('on');document.getElementById('t-rm').classList.remove('on');NH.renderSide();};
}

function bindEnded(){
  NH.au.addEventListener('ended', () => {
    const endedUid = NH.PLAYING_UID;
    if(endedUid === null || endedUid === undefined) return;
    setTimeout(async () => {
      if(String(NH.PLAYING_UID) !== String(endedUid)) return;
      if(NH.playMode === 'one'){
        NH.playback.seekSong(0).then(()=>NH.playback.play()).catch(()=>{});
        return;
      }
      await NH.stepSong(1);
    }, 0);
  });
}


function bindRematch(){
  document.getElementById('rem').onclick=()=>NH.openRematchMenu();
}
function bindLoop(){
  document.getElementById('loop').onclick=()=>NH.toggleLineLoop();
}
NH.LOOP_ROW = -1;
NH.playback.bindEvents = () => { bindAudioState(); bindMainControls(); bindMenus(); bindRate(); bindNav(); bindSongModes(); bindEnded(); bindRematch(); bindLoop(); };
})();
