import assert from 'node:assert/strict';
import {test} from 'node:test';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const session=require('../reference_workbench/static/session.js');
const project={schema_version:'1.0',course_name:'测试'};
const questions=[{question_id:'q1',kind:'short',options:[]}];
const fresh=()=>({q1:{choices:[],accepted_answers:['备选'],text:'公式',teacher_confirmed:true,
  rubric:[{score:2,description:''}],assets:[{name:'原图.png',mime:'image/png',
  data:'data:image/png;base64,YWJj',crop:{x:.1,y:.2,w:.7,h:.6}}]}});
test('reference session restores images, crops, stable IDs and incomplete rubric drafts',()=>{
  const answers=fresh();
  const restored=session.decode(session.encode(project,answers,questions),()=>questions);
  assert.deepEqual(restored.project,project);
  assert.deepEqual(restored.answers.q1,answers.q1);
  restored.answers.q1.assets[0].crop.x=.2;
  assert.equal(answers.q1.assets[0].crop.x,.1);
});
test('reference session rejects unknown versions, orphan answers and out-of-bounds crops',()=>{
  const data=JSON.parse(session.encode(project,fresh(),questions));
  assert.throws(()=>session.decode(JSON.stringify({...data,schema_version:2}),()=>questions));
  assert.throws(()=>session.decode(JSON.stringify(data),()=>[]));
  data.answers.q1.assets[0].crop.w=1;
  assert.throws(()=>session.decode(JSON.stringify(data),()=>questions));
});
test('reference session rejects active-content data URLs and malformed answer arrays',()=>{
  const answers=fresh();answers.q1.assets[0].data='data:text/html;base64,YWJj';
  assert.throws(()=>session.encode(project,answers,questions));
  answers.q1.assets=[];answers.q1.rubric='bad';
  assert.throws(()=>session.encode(project,answers,questions));
});
test('reference session only permits valid choice cardinality',()=>{
  const q=[{question_id:'q1',kind:'single',options:['A','B']}];
  const answers=fresh();answers.q1.choices=['A','B'];
  assert.throws(()=>session.encode(project,answers,q));
});
