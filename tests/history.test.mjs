import test from 'node:test';
import assert from 'node:assert/strict';
import {ProjectHistory} from '../web/static/history.js';
const model=()=>({revision:1,course_name:'',subjective_questions:[{id:'one',score:10,stem_image:null},{id:'two',score:20}],web_tiling:{starts:{one:{page:1,side:'R'},two:{page:2,side:'L'}}}});
test('undo/redo restores complete deleted questions, scores, images and layout',()=>{
  const h=new ProjectHistory(),p=model();p.subjective_questions[0].stem_image={data:'abc',rect:[0,0,30,40]};h.reset(p);
  p.subjective_questions.shift();delete p.web_tiling.starts.one;h.push(p,'删除题目');
  assert.equal(h.dirty,true);assert.equal(h.undoLabel,'删除题目');assert.equal(h.undo().subjective_questions[0].stem_image.data,'abc');
  assert.equal(h.dirty,false);assert.equal(h.redo().subjective_questions.length,1);
});
test('revision-only render and normalize do not create an undo step',()=>{
  const h=new ProjectHistory(),p=model();h.reset(p);p.revision++;assert.equal(h.push(p),false);assert.equal(h.dirty,false);
  p.web_tiling.computed=4;h.normalize(p);assert.equal(h.canUndo,false);assert.equal(h.dirty,false);
});
test('typing coalesces, but saved checkpoints and editing after undo do not',()=>{
  let time=0;const h=new ProjectHistory({clock:()=>time}),p=model();h.reset(p);
  p.course_name='a';h.push(p,'修改名称','field');time=100;p.course_name='ab';h.push(p,'修改名称','field');assert.equal(h.entries.length,2);
  h.markSaved();p.course_name='abc';h.push(p,'修改名称','field');assert.equal(h.entries.length,3);
  assert.equal(h.undo().course_name,'ab');assert.equal(h.dirty,false);
  p.course_name='new';h.push(p);assert.equal(h.canRedo,false);
});
test('save in progress retains its own image and never marks newer content clean',()=>{
  const h=new ProjectHistory(),p=model();h.reset(p);p.subjective_questions[0].stem_image={data:'large-image'};h.push(p);
  const saved=h.capture(p);p.subjective_questions[0].stem_image=null;h.push(p);h.markSaved(saved);
  assert.equal(h.dirty,true);assert.ok([...h.images.values()].includes('large-image'));
  assert.equal(h.undo().subjective_questions[0].stem_image.data,'large-image');assert.equal(h.dirty,false);
});
test('same picture is interned once across bounded history, even with different positions',()=>{
  const h=new ProjectHistory({limit:5}),p=model();p.subjective_questions[0].stem_image={data:'x'.repeat(5000),rect:[1,2,3,4]};h.reset(p);
  for(let i=0;i<20;i++){p.subjective_questions[0].stem_image.rect[0]=i;h.push(p);}
  assert.equal(h.images.size,1);assert.ok(h.entries.length<=6);assert.ok(h.bytes()<20000);
});
test('memory budget prunes old entries without inventing a saved state',()=>{
  const h=new ProjectHistory({byteLimit:2000}),p=model();h.reset(p);
  for(let i=0;i<20;i++){p.course_name=String(i).repeat(50);h.push(p);}
  assert.ok(h.entries.length<10);assert.equal(h.dirty,true);
  while(h.canUndo)h.undo();assert.equal(h.dirty,true);
});
test('new document resets all history, image refs and save state',()=>{
  const h=new ProjectHistory(),p=model();h.reset(p);p.course_name='edit';h.push(p);h.reset(model());
  assert.equal(h.canUndo,false);assert.equal(h.canRedo,false);assert.equal(h.dirty,false);
  h.reset(model(),{saved:false});assert.equal(h.dirty,true);
});
