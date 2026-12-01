const assert = require('node:assert/strict');
const vm = require('node:vm');
const test = require('node:test');
const {loadModule} = require('./helpers/frontend.cjs');

class Element {
  constructor(){
    this.id=''; this.textContent=''; this.hidden=false;
    this.children=[]; this.classes=new Set();
    this.classList={
      add: name=>this.classes.add(name),
      remove: name=>this.classes.delete(name),
      contains: name=>this.classes.has(name),
    };
  }
  appendChild(child){ this.children.push(child); return child; }
}

function makeDocument(){
  const body=new Element();
  const status=new Element(); status.id='audio-sync-status';
  body.appendChild(status);
  const elements=new Map([['audio-sync-status',status]]);
  return {
    body,
    createElement:()=>new Element(),
    getElementById(id){
      if(elements.has(id)) return elements.get(id);
      const element=body.children.find(child=>child.id===id) || null;
      if(element) elements.set(id,element);
      return element;
    },
  };
}

test('audio sync status is independent from result toast', async () => {
  const document=makeDocument();
  const context=vm.createContext({document,setTimeout:()=>1,clearTimeout:()=>{}});
  const {createUi}=await loadModule(context,'ui.js');
  const ui=createUi({getToken:()=>''});

  ui.done('保存完成');
  const toast=document.getElementById('toast');
  assert.ok(toast);
  assert.equal(toast.textContent,'保存完成');

  ui.audioSyncStatus('播放状态暂时无法同步');
  const status=document.getElementById('audio-sync-status');
  assert.ok(status);
  assert.equal(status.textContent,'播放状态暂时无法同步');
  assert.equal(status.hidden,false);
  assert.equal(toast.textContent,'保存完成');

  ui.audioSyncStatus('');
  assert.equal(status.textContent,'');
  assert.equal(status.hidden,true);
  assert.equal(toast.textContent,'保存完成');
});
