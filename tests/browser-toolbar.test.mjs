import test from 'node:test';
import assert from 'node:assert/strict';
import {commandEnabled,browserTourBridge} from '../web/static/browser-toolbar.js';
test('toolbar follows history, busy states and the nonmutating tour',()=>{
  const ready={busy:false,tour:false,canUndo:true,canRedo:false,canRecoverDraft:true};
  assert.equal(commandEnabled('undo',ready),true);assert.equal(commandEnabled('redo',ready),false);
  for(const command of ['save','saveAs','open','new','pdf','undo','redo','tour'])assert.equal(commandEnabled(command,{...ready,busy:true}),false);
  for(const command of ['about','recoverDraft','pdf','save'])assert.equal(commandEnabled(command,{...ready,tour:true}),false);
  assert.equal(commandEnabled('recoverDraft',{...ready,busy:true}),false);
});
test('browser onboarding persists completion and skip using the native callback contract',()=>{
  for(const outcome of ['completed','skipped']){
    const data=new Map(),storage={getItem:key=>data.get(key),setItem:(key,value)=>data.set(key,value)};
    const bridge=browserTourBridge(()=>storage);
    bridge.hasSeen(seen=>assert.equal(seen,false));
    bridge.finish(outcome,ok=>assert.equal(ok,true));
    browserTourBridge(()=>storage).hasSeen(seen=>assert.equal(seen,true));
  }
});
test('blocked browser storage does not trap editing or falsely report a saved preference',()=>{
  const bridge=browserTourBridge(()=>{throw Error('denied');});
  bridge.hasSeen(seen=>assert.equal(seen,true));
  bridge.finish('completed',ok=>assert.equal(ok,false));
});
test('invalid tour outcome is never persisted',()=>{
  browserTourBridge(()=>{assert.fail('must not access storage');}).finish('unknown',ok=>assert.equal(ok,false));
});

test('browser never enables draft recovery even if the supplied state allows it',()=>{
  assert.equal(commandEnabled('recoverDraft',{busy:false,tour:false,canRecoverDraft:true}),false);
});
