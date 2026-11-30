/* 播放纯函数：速度档位与标签 */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
const SPEED_VALUES = [1.25, 1.2, 1.1, 1.0, 0.9, 0.8, 0.7, 0.6, 0.5];
function normalizeSpeed(speed){
  speed = Math.max(0.5, Math.min(1.25, +speed || 1));
  return SPEED_VALUES.reduce((best, v) =>
    Math.abs(v - speed) < Math.abs(best - speed) ? v : best, SPEED_VALUES[0]);
}
function speedLabel(speed){
  const text=(+speed || 1).toFixed(2).replace(/0$/, '');
  return text + '×';
}
function keyLabel(key){
  return key ? (key > 0 ? '+' + key : String(key)) : '原调';
}
const PLAY_MODE_ORDER = ['list', 'one', 'shuffle'];
const PLAY_MODE_LABEL = {list: '列表循环', one: '单曲循环', shuffle: '随机播放'};
Object.assign(NH, {SPEED_VALUES, normalizeSpeed, speedLabel, keyLabel, PLAY_MODE_ORDER, PLAY_MODE_LABEL});
})();
