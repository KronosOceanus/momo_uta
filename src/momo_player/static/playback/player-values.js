/* 播放纯函数：速度档位、标签与时间显示 */
export const SPEED_VALUES = Object.freeze([1.25, 1.2, 1.1, 1.0, 0.9, 0.8, 0.7, 0.6, 0.5]);
export function normalizeSpeed(speed){
  speed = Math.max(0.5, Math.min(1.25, +speed || 1));
  return SPEED_VALUES.reduce((best, v) =>
    Math.abs(v - speed) < Math.abs(best - speed) ? v : best, SPEED_VALUES[0]);
}
export function speedLabel(speed){
  const text=(+speed || 1).toFixed(2).replace(/0$/, '');
  return text + '×';
}
export function keyLabel(key){
  return key ? (key > 0 ? '+' + key : String(key)) : '原调';
}
export function fmtTime(t){
  if(!isFinite(t)||t<0) t=0;
  const m=Math.floor(t/60), s=Math.floor(t%60);
  return `${m}:${String(s).padStart(2,'0')}`;
}
