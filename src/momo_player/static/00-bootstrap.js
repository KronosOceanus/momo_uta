/* 启动与对外 facade：唯一全局仍是 window.NH */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
NH.app = NH.app || {};          // Python / 热键 / demo 的稳定入口
NH.player = NH.player || {};    // 查看歌曲、页面模式
NH.editor = NH.editor || {};    // LRC 编辑
NH.playback = NH.playback || {};// 音频、播放模式
NH.library = NH.library || {};  // 曲库、歌单
NH.ui = NH.ui || {};            // toast / busy / confirm

function bindFacade(){
  if(NH.__booted) return;
  NH.__booted = true;

  // 应用级入口：Python evaluate_js 只依赖这一组。
  NH.app.done = (...a) => NH.done?.(...a);
  NH.app.prepareShutdown = (...a) => NH.prepareShutdown?.(...a);
  NH.app.prepareBackgroundFlush = (...a) => NH.prepareBackgroundFlush?.(...a);
  NH.app.mediaPrev = () => NH.mediaPrev?.();
  NH.app.mediaNext = () => NH.mediaNext?.();
  NH.app.mediaToggle = () => NH.mediaToggle?.();
  NH.app.load = (...a) => NH.load?.(...a);

  // UI owner：toast / busy / lock / confirm 的稳定入口。
  NH.ui.toast = (...a) => NH.toast?.(...a);
  NH.ui.clearToast = (...a) => NH.clearToast?.(...a);
  NH.ui.flash = (...a) => NH.flash?.(...a);
  NH.ui.busy = (...a) => NH.busy?.(...a);
  NH.ui.lock = (...a) => NH.lock?.(...a);
  NH.ui.confirm = (...a) => NH.uiConfirm?.(...a);
  NH.ui.prompt = (...a) => NH.uiPrompt?.(...a);

  // 查看歌曲 / 页面模式。
  NH.player.load = (...a) => NH.load?.(...a);
  NH.player.setViewMode = mode => { NH.VIEW_MODE = mode; NH.syncModes?.(); };
  NH.player.snapshot = () => ({song: NH.S, lines: NH.LINES, view: NH.VIEW_MODE});

  // LRC 编辑。
  NH.editor.open = (...a) => NH.openLrcEditor?.(...a);
  NH.editor.save = (...a) => NH.saveLrc?.(...a);
  NH.editor.flush = (...a) => NH.flushLrc?.(...a);
  NH.editor.markDirty = () => NH.markDirty?.();
  NH.editor.snapshot = () => NH.snapshot?.();
  NH.editor.undo = () => NH.undo?.();
  NH.editor.redo = () => NH.redo?.();
  NH.editor.replace = (...a) => NH.replaceLrc?.(...a);

  // 播放。

  // 曲库。
  NH.library.refresh = () => NH.loadLib?.();
  NH.library.select = (...a) => NH.selectSongRange?.(...a);

  // 初始化由 bootstrap 统一触发；模块顶层不再互相调用。
  // 状态 -> 播放 -> 曲库 -> 编辑器 -> 快捷键；单个 init 失败不能拖垮快捷键。
  const runInit = (name, fn) => {
    try { fn?.(); }
    catch(e){
      NH.__bootError = name + ': ' + (e && e.message || e);
      try { NH.reportClientError?.('nh_boot', NH.__bootError, e && e.stack || ''); } catch(_) {}
      console.error('[nh boot]', name, e);
    }
  };
  runInit('player', NH.player.init);
  runInit('playback', NH.playback.init);
  runInit('library', NH.library.init);
  runInit('editor', NH.editor.init);
  runInit('shortcuts', NH.shortcuts && NH.shortcuts.init);
}

NH.boot = bindFacade;
if(document.readyState === 'loading')
  document.addEventListener('DOMContentLoaded', bindFacade, {once: true});
else
  setTimeout(bindFacade, 0);
})();

