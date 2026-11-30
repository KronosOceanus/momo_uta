/* 页面最后执行：确保所有模块定义完成后再 boot。 */
(function(){
'use strict';
const NH = window.NH || (window.NH = {});
if(NH.boot) NH.boot();
})();
