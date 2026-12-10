/* Desktop-only reference model. No .jypaper writes or prototype format migration. */
(function(root){
'use strict';
const FORMAT='papercraft-desktop-reference', VERSION=2, MAX_BYTES=64*1024*1024;
const kinds={single:'单选',multi:'多选',judge:'判断',fill:'填空',short:'简答',calculation:'计算',drawing:'作图',essay:'论述',comprehensive:'综合',other:'其他',english_writing:'英语作文'};
const isObject=v=>v!==null&&typeof v==='object'&&!Array.isArray(v);
const clone=v=>JSON.parse(JSON.stringify(v));
const idOk=v=>typeof v==='string'&&/^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(v)&&!['__proto__','constructor','prototype'].includes(v);
function questions(project){
 if(!isObject(project)||(project.schema_version||'1.0')!=='1.0')throw Error('项目格式不受支持');
 let result=[],seen=new Set(),group=0,last='';
 function add(id,kind,score,options=[],blanks=[]){
  if(!idOk(id)||seen.has(id)||!Object.hasOwn(kinds,kind)||!Number.isFinite(Number(score))||Number(score)<0)throw Error('题目 ID、题型或分值无效');
  seen.add(id);result.push({id,kind,score:Number(score),options,blanks,group,number:result.filter(q=>q.group===group).length+1});
 }
 for(const s of project.objective_sections||[]){if(!s.question_ids?.length)continue;group++;for(const id of s.question_ids)add(id,s.kind,s.score_per_question,(s.option_labels||[]).map(String));}
 for(const s of project.subjective_questions||[]){if(s.kind!==last){group++;last=s.kind;}
  const blanks=s.kind==='fill'?(s.fill_blanks?.length?s.fill_blanks:[{id:s.id+'-blank-1',score:s.score}]).map(b=>({id:b.id,score:Number(b.score)})):[];
  if(blanks.some(b=>!idOk(b.id)||!Number.isFinite(b.score)||b.score<0)||new Set(blanks.map(b=>b.id)).size!==blanks.length)throw Error('小空 ID 或分值无效');
  add(s.id,s.kind,s.score,[],blanks);
 }
 if(!result.length)throw Error('项目中没有题目');return result;
}
// Keep answer order intact and preserve caret positions when formatting single/judge input.
// Multi-answer questions still use whitespace as a delimiter between answers.
function formatGroupInput(kind,raw,start=raw.length,end=start){
 const upper=raw.replace(/[a-z]/g,c=>c.toUpperCase());
 if(kind==='multi')return {value:upper,start,end};
 const letters=upper.replace(/\s/gu,'');
 const value=(letters.match(/.{1,5}/gu)?.join(' ')||'')+(letters.length&&letters.length%5===0?' ':'');
 function position(offset){
  const count=[...upper.slice(0,offset).replace(/\s/gu,'')].length;
  if(!count)return 0;
  const base=count+Math.floor((count-1)/5);
  return offset===upper.length&&count%5===0?base+1:base;
 }
 return {value,start:position(start),end:position(end)};
}
function parseGroup(kind,raw,qs){
 const tokens=kind==='multi'?raw.trim()?raw.trim().split(/\s+/u):[]:[...raw.replace(/\s/gu,'')];
 const errors=[];
 tokens.forEach((token,i)=>{const upper=token.toUpperCase(),options=new Set((qs[i]?.options||[]).map(x=>x.toUpperCase()));if(kind==='multi'){
  if(!/^[A-Z]+$/.test(upper)||new Set(upper).size!==upper.length||[...upper].some(c=>!options.has(c)))errors.push(`第${i+1}题选项无效或重复`);
 }else if(kind==='judge'? !/^[TF]$/.test(upper):!options.has(upper)||upper.length!==1)errors.push(`第${i+1}题答案无效`);
 });
 if(tokens.length!==qs.length)errors.push(`已填 ${tokens.length} / 应填 ${qs.length}`);
 return {tokens,errors,groups:Array.from({length:Math.ceil(tokens.length/5)},(_,i)=>({from:i*5+1,to:Math.min(tokens.length,i*5+5),text:tokens.slice(i*5,i*5+5).map(token=>token.toUpperCase()).join(kind==='multi'?' · ':'')}))};
}
function fresh(q){return {id:q.id,kind:q.kind,score:q.score,objective:'',blanks:q.blanks.map(b=>({id:b.id,score:b.score,standard:'',alternatives:'',rubric:''})),content:[],rubric:'',extra:'',no_common:false,confirmed:false};}
function validate(data,qs){
 if(!isObject(data)||data.format!==FORMAT||data.schema_version!==VERSION||!Array.isArray(data.question_snapshot)||!isObject(data.answers)||!isObject(data.common_rubrics)||!isObject(data.objective_inputs)||!/^[a-f0-9]{64}$/.test(data.project_sha256||''))throw Error('不是受支持的桌面参考答案文件（版本 2）');
 if(JSON.stringify(data.question_snapshot)!==JSON.stringify(qs.map(snapshot)))throw Error('题目快照与答题卡不一致');
 const ids=new Set(qs.map(q=>q.id));if(Object.keys(data.answers).some(id=>!ids.has(id)))throw Error('答案包含未知题目');
 for(const q of qs){const a=data.answers[q.id];if(!isObject(a)||a.id!==q.id||a.kind!==q.kind||a.score!==q.score||typeof a.objective!=='string'||typeof a.rubric!=='string'||typeof a.extra!=='string'||typeof a.no_common!=='boolean'||typeof a.confirmed!=='boolean'||!Array.isArray(a.blanks)||!Array.isArray(a.content))throw Error('题目答案损坏');
  if(a.blanks.length!==q.blanks.length||a.blanks.some((b,i)=>!isObject(b)||b.id!==q.blanks[i].id||b.score!==q.blanks[i].score||['standard','alternatives','rubric'].some(k=>typeof b[k]!=='string')))throw Error('小空答案与题目不一致');
  for(const part of a.content){if(!isObject(part)||!['text','image'].includes(part.type))throw Error('图文内容损坏');if(part.type==='text'){if(typeof part.text!=='string')throw Error('文字内容损坏');}else{
   if(typeof part.name!=='string'||!['image/png','image/jpeg','image/webp'].includes(part.mime)||typeof part.data!=='string'||!part.data.startsWith(`data:${part.mime};base64,`)||!/^[A-Za-z0-9+/]+={0,2}$/.test(part.data.split(',')[1]))throw Error('图片格式损坏');
   const c=part.crop;if(!isObject(c)||![c.x,c.y,c.w,c.h].every(Number.isFinite)||c.x<0||c.y<0||c.w<=0||c.h<=0||c.x+c.w>1.000001||c.y+c.h>1.000001)throw Error('裁剪范围无效');
  }}
 }
 for(const [k,v] of Object.entries(data.objective_inputs))if(!['single','multi','judge'].includes(k)||typeof v!=='string')throw Error('客观题输入无效');
 for(const [k,v] of Object.entries(data.common_rubrics))if(!Object.hasOwn(kinds,k)||typeof v!=='string')throw Error('通用评分标准无效');
 return data;
}
function snapshot(q){return {id:q.id,kind:q.kind,score:q.score,options:q.options,blanks:q.blanks};}
function create(qs,sha){const answers=Object.create(null);qs.forEach(q=>answers[q.id]=fresh(q));return {format:FORMAT,schema_version:VERSION,project_sha256:sha,question_snapshot:qs.map(snapshot),common_rubrics:{},objective_inputs:{},answers};}
function decode(text,qs,sha){if(new TextEncoder().encode(text).length>MAX_BYTES)throw Error('参考答案文件超过 64 MB');const data=validate(JSON.parse(text.replace(/^\uFEFF/,'')),qs);if(data.project_sha256!==sha)throw Error('文件绑定的是另一份答题卡或原项目已更改');return data;}
function encode(data,qs){validate(data,qs);const text=JSON.stringify(data,null,2);if(new TextEncoder().encode(text).length>MAX_BYTES)throw Error('参考答案文件超过 64 MB');return text;}
function readiness(qs,data){let errors=[];for(const kind of ['single','multi','judge']){const group=qs.filter(q=>q.kind===kind);if(!group.length)continue;const value=data.objective_inputs[kind]??group.map(q=>data.answers[q.id].objective).join(kind==='multi'?' ':'');errors.push(...parseGroup(kind,value,group).errors.map(e=>`${kinds[kind]}：${e}`));}
 for(const q of qs){const a=data.answers[q.id];if(q.kind==='fill'&&a.blanks.some(b=>!b.standard.trim()))errors.push(`${q.id} 存在未填写的小空`);if(!['single','multi','judge'].includes(q.kind)&&!((data.common_rubrics[q.kind]&&!a.no_common)||a.rubric.trim()||(q.kind==='fill'&&a.blanks.every(b=>b.rubric.trim()))))errors.push(`${q.id} 缺少评分标准`);if(!['single','multi','judge','fill','english_writing'].includes(q.kind)&&!a.content.some(p=>p.type==='image'||p.text?.trim()))errors.push(`${q.id} 缺少参考答案`);if(!a.confirmed)errors.push(`${q.id} 未核对`);}
 return errors;
}
const api={FORMAT,VERSION,kinds,questions,formatGroupInput,parseGroup,create,decode,encode,readiness};
if(typeof module==='object'&&module.exports)module.exports=api;else root.ReferenceModel=api;
})(globalThis);
