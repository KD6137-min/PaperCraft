import assert from 'node:assert/strict';
import {test} from 'node:test';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url), M=require('../reference_workbench/desktop/model.js');
const sha='a'.repeat(64);
const project={schema_version:'1.0',objective_sections:[{kind:'single',question_ids:['s1','s2','s3','s4','s5','s6'],option_labels:['A','B','C','D'],score_per_question:2},{kind:'multi',question_ids:['m1','m2'],option_labels:['A','B','C','D'],score_per_question:3},{kind:'judge',question_ids:['j1','j2'],score_per_question:1}],subjective_questions:[{id:'f1',kind:'fill',score:5,fill_blanks:[{id:'b1',score:2},{id:'b2',score:3}]},{id:'w1',kind:'english_writing',score:15},{id:'e1',kind:'short',score:6},{id:'e2',kind:'short',score:6}]};
const qs=M.questions(project), group=k=>qs.filter(q=>q.kind===k);
test('single input preserves case, pasted whitespace, 5-item groups and middle edits',()=>{
 const first=M.parseGroup('single','aB b a b c',group('single'));
 assert.equal(first.tokens.join(''),'aBbab c'.replaceAll(' ',''));
 assert.equal(first.groups[0].from,1);assert.equal(first.groups[0].to,5);
 assert.equal(first.groups[1].from,6);
 assert.equal(first.errors.length,0);
 assert.deepEqual(M.parseGroup('single','abbab',group('single')).errors,['已填 5 / 应填 6']);
 assert.ok(M.parseGroup('single','aXbbab',group('single')).errors.some(x=>x.includes('第2题')));
 assert.deepEqual(M.parseGroup('single','aBcab',group('single')).tokens,['a','B','c','a','b']);
});
test('objective input groups every five, uppercases, and retains edit caret',()=>{
 assert.deepEqual(M.formatGroupInput('single','abcde'),{value:'ABCDE ',start:6,end:6});
 assert.deepEqual(M.formatGroupInput('single','abcdefghij'),{value:'ABCDE FGHIJ ',start:12,end:12});
 assert.deepEqual(M.formatGroupInput('single','abcdcfghijK'),{value:'ABCDC FGHIJ K',start:13,end:13});
 assert.deepEqual(M.formatGroupInput('single','ab cd ef',3),{value:'ABCDE F',start:2,end:2});
 assert.deepEqual(M.formatGroupInput('judge','t fTff t'),{value:'TFTFF T',start:7,end:7});
 assert.deepEqual(M.formatGroupInput('single','ABCDE XF',7),{value:'ABCDE XF',start:7,end:7});
 assert.deepEqual(M.formatGroupInput('multi','ab acd ',6),{value:'AB ACD ',start:6,end:6});
 const twenty=Array.from({length:20},(_,i)=>({options:['A','B','C','D'],id:`s${i}`}));
 const groups=M.parseGroup('single','abcdc badcd abcda dcbac',twenty).groups;
 assert.deepEqual(groups.map(g=>`${g.from}-${g.to}\uFF1A${g.text}`),['1-5\uFF1AABCDC','6-10\uFF1ABADCD','11-15\uFF1AABCDA','16-20\uFF1ADCBAC']);
});
test('multi whitespace splitting and duplicate option detection, T/F judge',()=>{
 assert.deepEqual(M.parseGroup('multi','ab\n acd ',group('multi')).tokens,['ab','acd']);
 assert.ok(M.parseGroup('multi','aa ab',group('multi')).errors.some(e=>e.includes('重复')));
 assert.ok(M.parseGroup('multi','ad ab',[{options:['A','B']},{options:['A','B']}]).errors.some(e=>e.includes('第1题')));
 assert.deepEqual(M.parseGroup('judge','T f',group('judge')).errors,[]);
 assert.ok(M.parseGroup('judge','T X',group('judge')).errors.some(e=>e.includes('第2题')));
});
test('stable blank IDs, ordered images/crops and standards survive save/reopen',()=>{
 const data=M.create(qs,sha);assert.deepEqual(data.answers.f1.blanks.map(b=>[b.id,b.score]),[['b1',2],['b2',3]]);
 data.answers.f1.blanks[1].alternatives='New York\nNYC';data.answers.f1.blanks[1].rubric='意义相同得3分';
 data.common_rubrics.short='步骤给分';data.answers.e1.rubric='本题补充';data.answers.e2.no_common=true;
 data.answers.w1.extra='excellent\nby contrast';data.answers.w1.rubric='内容与语言';
 data.answers.e1.content=[{type:'text',text:'甲'}, {type:'image',name:'1.png',mime:'image/png',data:'data:image/png;base64,YWJj',crop:{x:.1,y:.2,w:.5,h:.6}},{type:'text',text:'乙'},{type:'image',name:'2.png',mime:'image/png',data:'data:image/png;base64,YWJj',crop:{x:0,y:0,w:1,h:1}}];
 data.objective_inputs.single='abbabX';assert.ok(M.readiness(qs,data).some(e=>e.includes('无效')));
 const restored=M.decode(M.encode(data,qs),qs,sha);assert.deepEqual(restored.answers.e1.content,data.answers.e1.content);
 assert.equal(restored.common_rubrics.short,'步骤给分');assert.equal(restored.answers.e2.no_common,true);
 assert.equal(restored.answers.w1.extra,'excellent\nby contrast');assert.equal(restored.answers.f1.blanks[1].alternatives,'New York\nNYC');
});
test('reject mismatched source, changed question snapshot, prototype v1, bad crop',()=>{
 const data=M.create(qs,sha),text=M.encode(data,qs);
 assert.throws(()=>M.decode(text,qs,'b'.repeat(64)),/绑定/);
 assert.throws(()=>M.decode(text,qs.slice(1),sha),/快照/);
 assert.throws(()=>M.decode(JSON.stringify({format:'papercraft-reference-session',schema_version:1}),qs,sha));
 data.answers.e1.content=[{type:'image',name:'x',mime:'image/png',data:'data:image/png;base64,YWJj',crop:{x:.8,y:0,w:.5,h:1}}];
 assert.throws(()=>M.encode(data,qs),/裁剪/);
});

test('bundled demo is complete, correctly bound and covers every advertised kind', async()=>{
 const fs=await import('node:fs'),crypto=await import('node:crypto');
 const root=new URL('../reference_workbench/desktop/examples/',import.meta.url);
 const raw=fs.readFileSync(new URL('demo.jypaper',root));
 const questions=M.questions(JSON.parse(raw)),sha=crypto.createHash('sha256').update(raw).digest('hex');
 const data=M.decode(fs.readFileSync(new URL('demo.jyref',root),'utf8'),questions,sha);
 assert.equal(questions.reduce((n,q)=>n+q.score,0),100);
 assert.deepEqual(M.readiness(questions,data),[]);
 assert.deepEqual(new Set(questions.map(q=>q.kind)),new Set(['single','multi','judge','fill','short','calculation','english_writing']));
 assert.deepEqual(data.answers['demo-calculation'].content.map(p=>p.type),['text','image','text']);
});

test('comprehensive answers use rich content and natural-language rubrics',()=>{
 const qs=M.questions({schema_version:'1.0',subjective_questions:[{id:'combined',kind:'comprehensive',score:20}]});
 assert.equal(M.kinds.comprehensive,'综合');
 const data=M.create(qs,sha),a=data.answers.combined;
 a.content=[{type:'text',text:'（1）先分析条件；（2）再建立关系并求解。'}];
 a.rubric='第（1）问8分；第（2）问12分。';a.confirmed=true;
 assert.deepEqual(M.readiness(qs,data),[]);
 assert.deepEqual(M.decode(M.encode(data,qs),qs,sha).answers.combined,a);
});
