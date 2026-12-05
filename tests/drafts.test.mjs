import test from 'node:test';
import assert from 'node:assert/strict';
import {DraftWriter} from '../web/static/drafts.js';
const p=value=>({course_name:value,subjective_questions:[]});
test('autosave serializes writes and retains newest edit during in-flight write',async()=>{
  let release; const gate=new Promise(r=>release=r), writes=[];
  const writer=new DraftWriter({save:async r=>{writes.push(r);if(writes.length===1)await gate;}},()=>{},60000);
  writer.changed(p('first'));const saving=writer.flush();writer.changed(p('second'));release();await saving;await writer.flush();
  assert.deepEqual(writes.map(r=>r.project.course_name),['first','second']);assert.equal(writer.saved,2);
});
test('failed save is retryable and does not acknowledge success',async()=>{
  let fail=true;const states=[];
  const writer=new DraftWriter({save:async()=>{if(fail)throw Error('quota');}},s=>states.push(s),60000);
  writer.changed(p('keep'));await assert.rejects(writer.flush());assert.equal(writer.saved,0);
  fail=false;await writer.flush();assert.equal(writer.saved,1);assert.ok(states.includes('error'));
});
test('new project waits for previous draft; independent document identity',async()=>{
  const writes=[];const writer=new DraftWriter({save:async r=>writes.push(r)},()=>{},60000);
  const old=writer.id;writer.changed(p('old'));await writer.newDocument();assert.notEqual(writer.id,old);
  writer.changed(p('new'));await writer.flush();assert.equal(writes.length,2);assert.equal(writes[0].id,old);
});

import {apiUrl} from '../web/static/api-path.js';
test('hashed assets keep API requests at the editor root',()=>{
  assert.equal(apiUrl('/api/render','https://example.test/answer-card/assets/0123456789abcdef01234567/api-path.js'),'https://example.test/answer-card/api/render');
});
