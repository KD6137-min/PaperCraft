'use strict';
const $=s=>document.querySelector(s), M=ReferenceModel;
let bridge=null,project=null,qs=[],data=null,current=null,dirty=false,busy=false,revision=0,selectedImage=null,savedRange=null,cropHistory=[],richHistory=new Map();
function notice(text,error=false){$('#notice').textContent=text;$('#notice').style.color=error?'#af2424':'';}
function answer(){return data.answers[current.id];}
function delivery(){for(const id of ['save','saveAs','openAnswer','confirmAll'])$('#'+id).disabled=!data;if(!data)return;const errors=M.readiness(qs,data);$('#deliveryState').textContent=errors.length?`待完善或核对 ${errors.length} 项`:'本地核对完成 · 未验证 ejgb';}
function change(ids=[current.id]){dirty=true;revision++;for(const id of ids)data.answers[id].confirmed=false;if(current)$('#confirmed').checked=answer().confirmed;renderNav();delivery();}
function confirmLeaving(){return !dirty||window.confirm('参考答案尚未保存；继续将放弃这些修改。是否继续？');}
function renderNav(){
 const nav=$('#navigation');nav.replaceChildren();
 const renderedKinds=new Set();let group=-1;
 for(const q of qs){
  const objective=['single','multi','judge'].includes(q.kind);
  if(objective&&renderedKinds.has(q.kind))continue;
  if(objective){
   if(!renderedKinds.size){const heading=document.createElement('h4');heading.textContent='客观题';nav.append(heading);}
   renderedKinds.add(q.kind);
   const questions=qs.filter(item=>item.kind===q.kind),confirmed=questions.filter(item=>data.answers[item.id].confirmed).length;
   const button=document.createElement('button');button.dataset.objectiveKind=q.kind;
   button.textContent=`${M.kinds[q.kind]} · ${questions.length} 题`;
   const status=document.createElement('small');status.textContent=`已核对 ${confirmed} / ${questions.length}`;button.append(status);
   button.className=(current?.kind===q.kind?'active ':'')+(confirmed===questions.length?'done':'');
   button.onclick=()=>select(q);nav.append(button);continue;
  }
  if(q.group!==group){group=q.group;const heading=document.createElement('h4');heading.textContent=M.kinds[q.kind];nav.append(heading);}
  const button=document.createElement('button');button.dataset.questionId=q.id;
  button.textContent=`${q.number}. ${M.kinds[q.kind]}  ${q.score}分 ${data.answers[q.id].confirmed?'✓':''}`;
  button.className=(q===current?'active ':'')+(data.answers[q.id].confirmed?'done':'');button.onclick=()=>select(q);nav.append(button);
 }
}
function select(q){
 if(busy)return;
 current=q;selectedImage=null;savedRange=null;cropHistory=[];$('#identity').title='';
 const objective=['single','multi','judge'].includes(q.kind);
 $('#start').hidden=true;$('#editor').hidden=false;
 if(objective){
  const questions=groupQuestions(),score=questions.reduce((sum,item)=>sum+item.score,0);
  $('#title').textContent=`${M.kinds[q.kind]} · 整组录入`;
  $('#identity').textContent=`共 ${questions.length} 题 · ${Number(score.toFixed(6))} 分 · 在下方连续录入并整组核对`;
 }else{
  $('#title').textContent=`${M.kinds[q.kind]} · 第 ${q.number} 题`;
  $('#identity').textContent=`满分 ${q.score} 分 · 答案与原答题卡题目绑定`;
  $('#identity').title=`题目 ID：${q.id}`;
 }
 $('#confirmed').parentElement.hidden=objective;
 $('#confirmed').checked=answer().confirmed;$('#objective').hidden=!objective;$('#fill').hidden=q.kind!=='fill';
 $('#subjective').hidden=q.kind==='fill'||q.kind==='english_writing'||objective;
 $('#rubrics').hidden=objective;$('#english').hidden=q.kind!=='english_writing';
 if(objective)renderGroup();if(q.kind==='fill')renderBlanks();if(!$('#subjective').hidden)renderRich();if(!$('#rubrics').hidden)renderRubrics();renderNav();
}
function groupQuestions(){return qs.filter(q=>q.kind===current.kind);}
function groupValue(){return data.objective_inputs[current.kind]??groupQuestions().map(q=>data.answers[q.id].objective).join(current.kind==='multi'?' ':'');}
function renderGroup(){const input=$('#groupInput');input.value=M.formatGroupInput(current.kind,groupValue()).value;input.placeholder=current.kind==='multi'?'每题一组，空格或换行分隔，例如 AB ACD B ABC':current.kind==='judge'?'连续输入 T/F，例如 TFTFF':'连续输入，例如 ABBAB';updateGroupDisplay();}
function updateGroupDisplay(){const result=M.parseGroup(current.kind,$('#groupInput').value,groupQuestions());$('#count').textContent=`已填${result.tokens.length}/应填${groupQuestions().length}`;$('#groupErrors').textContent=result.errors.filter(e=>!e.startsWith('\u5DF2\u586B ')).join('；');const host=$('#groupPreview');host.replaceChildren();for(let i=0;i<result.groups.length;i+=4){const row=document.createElement('div');row.className='preview-row';for(const g of result.groups.slice(i,i+4)){const item=document.createElement('span');item.textContent=`${g.from}-${g.to}\uFF1A${g.text}`;row.append(item);}host.append(row);}return result;}
function inputGroup(){
 const input=$('#groupInput'),formatted=M.formatGroupInput(current.kind,input.value,input.selectionStart,input.selectionEnd);
 if(input.value!==formatted.value){input.value=formatted.value;input.setSelectionRange(formatted.start,formatted.end);}
 const group=groupQuestions(),result=updateGroupDisplay();data.objective_inputs[current.kind]=input.value;
 const affected=group.filter((q,i)=>data.answers[q.id].objective!==(result.tokens[i]||'')).map(q=>q.id);
 group.forEach((q,i)=>data.answers[q.id].objective=result.tokens[i]||'');
 change(result.tokens.length>group.length?group.map(q=>q.id):affected);
}
$('#groupInput').oninput=e=>{if(!e.isComposing)inputGroup();};
$('#groupInput').oncompositionend=inputGroup;
// A generated trailing separator is not an answer: Backspace deletes the fifth answer,
// rather than repeatedly deleting a space that formatting would recreate.
$('#groupInput').onkeydown=e=>{const input=e.currentTarget,pos=input.selectionStart;if(e.key!=='Backspace'||e.ctrlKey||e.metaKey||e.altKey||current?.kind==='multi'||pos!==input.selectionEnd||pos<2||pos%6!==0||input.value[pos-1]!==' ')return;e.preventDefault();input.setRangeText('',pos-2,pos,'end');inputGroup();};
$('#confirmGroup').onclick=()=>{const result=updateGroupDisplay();if(result.errors.length)return notice('先修正本类客观题输入，再核对。',true);groupQuestions().forEach(q=>data.answers[q.id].confirmed=true);$('#confirmed').checked=true;dirty=true;revision++;renderNav();delivery();notice('已核对本类题；请保存参考答案。');};
function field(text,value,changeField,rows=3){const el=document.createElement('textarea');el.value=value;el.rows=rows;el.placeholder=text;el.setAttribute('aria-label',text);el.oninput=()=>changeField(el.value);return el;}
function renderBlanks(){const host=$('#blankRows');host.replaceChildren();answer().blanks.forEach((blank,i)=>{const row=document.createElement('div');row.className='blank-row';const label=document.createElement('strong');label.textContent=`第 ${i+1} 空\n${blank.score}分`;row.append(label);for(const [key,name] of [['standard','标准答案'],['alternatives','可选答案（每行一个）'],['rubric','评分标准']])row.append(field(name,blank[key],value=>{blank[key]=value;change();},3));host.append(row);});}
function renderRubrics(){const a=answer();$('#common').value=data.common_rubrics[current.kind]||'';$('#rubric').value=a.rubric;$('#extra').value=a.extra;$('#noCommon').checked=a.no_common;effective();}
function effective(){const a=answer();$('#effective').textContent=`交付核对 · 满分 ${current.score} 分\n通用标准：${a.no_common?'（本题不使用）':data.common_rubrics[current.kind]||'（未填）'}\n本题补充：${a.rubric||'（未填）'}`;}
$('#common').oninput=()=>{data.common_rubrics[current.kind]=$('#common').value;change(qs.filter(q=>q.kind===current.kind&&!data.answers[q.id].no_common).map(q=>q.id));effective();};
$('#noCommon').onchange=()=>{answer().no_common=$('#noCommon').checked;change();effective();};
$('#rubric').oninput=()=>{answer().rubric=$('#rubric').value;change();effective();};
$('#extra').oninput=()=>{answer().extra=$('#extra').value;change();};
$('#confirmed').onchange=()=>{answer().confirmed=$('#confirmed').checked;dirty=true;revision++;renderNav();delivery();};
$('#confirmAll').onclick=()=>{if(!data)return;const errors=M.readiness(qs,data).filter(e=>!e.endsWith('未核对'));if(errors.length)return notice(errors.join('；'),true);qs.forEach(q=>data.answers[q.id].confirmed=true);dirty=true;revision++;$('#confirmed').checked=true;renderNav();delivery();notice('整份答案已核对，请保存。');};
// Contenteditable is plain text plus image nodes. Never persist HTML or accept pasted HTML.
function collect(){const out=[],root=$('#rich');function text(t){if(!t)return;const last=out.at(-1);if(last?.type==='text')last.text+=t;else out.push({type:'text',text:t});}
 function visit(node){if(node.nodeType===Node.TEXT_NODE){text(node.textContent);return;}if(node.nodeType!==Node.ELEMENT_NODE)return;if(node.tagName==='IMG'){out.push(JSON.parse(node.dataset.part));return;}if(node.tagName==='BR'){text('\n');return;}const before=out.length;for(const child of node.childNodes)visit(child);if(['DIV','P'].includes(node.tagName)&&node!==root&&out.length>=before)text('\n');}
 for(const child of root.childNodes)visit(child);return out;}
function syncRich(){answer().content=collect();change();}
function rememberRich(){const stack=richHistory.get(current.id)||[];stack.push(JSON.stringify(answer().content));if(stack.length>30)stack.shift();richHistory.set(current.id,stack);}
$('#undoRich').onclick=()=>{const stack=richHistory.get(current.id);if(!stack?.length)return;answer().content=JSON.parse(stack.pop());renderRich();change();};
function imageNode(part){const image=document.createElement('img');image.src=part.data;image.alt=part.name;image.dataset.part=JSON.stringify(part);image.style.clipPath=`inset(${part.crop.y*100}% ${(1-part.crop.x-part.crop.w)*100}% ${(1-part.crop.y-part.crop.h)*100}% ${part.crop.x*100}%)`;return image;}
function renderRich(){selectedImage=null;savedRange=null;cropHistory=[];const root=$('#rich');root.replaceChildren();for(const part of answer().content){if(part.type==='text')root.append(document.createTextNode(part.text));else root.append(imageNode(part));}$('#cropTools').hidden=true;}
$('#rich').oninput=syncRich;
$('#rich').ondragover=e=>e.preventDefault();
$('#rich').ondrop=e=>{e.preventDefault();notice('请使用添加图片按钮或粘贴截图，避免拖入未知网页格式。',true);};
$('#rich').onmouseup=$('#rich').onkeyup=()=>{const sel=getSelection();if(sel.rangeCount&&$('#rich').contains(sel.anchorNode))savedRange=sel.getRangeAt(0).cloneRange();};
$('#rich').onclick=e=>{for(const img of $('#rich').querySelectorAll('img'))img.classList.remove('selected');const next=e.target.tagName==='IMG'?e.target:null;if(next!==selectedImage)cropHistory=[];selectedImage=next;$('#cropTools').hidden=!selectedImage;if(selectedImage){selectedImage.classList.add('selected');showCrop();}};
function insertionRange(){const root=$('#rich');if(savedRange&&root.contains(savedRange.commonAncestorContainer))return savedRange.cloneRange();const r=document.createRange();r.selectNodeContents(root);r.collapse(false);return r;}
function insert(node){rememberRich();const r=insertionRange();r.deleteContents();r.insertNode(node);r.setStartAfter(node);r.collapse(true);const sel=getSelection();sel.removeAllRanges();sel.addRange(r);savedRange=r.cloneRange();$('#rich').focus();syncRich();}
$('#addText').onclick=()=>{if(!$('#insertText').value)return $('#insertText').focus();insert(document.createTextNode($('#insertText').value));$('#insertText').value='';};
$('#addImage').onclick=()=>$('#imageFile').click();
async function insertImage(file){if(busy)throw Error("请等待当前操作完成");if(!['image/png','image/jpeg','image/webp'].includes(file.type)||file.size>12*1024*1024)throw Error('仅支持 12 MB 以内的 PNG/JPEG/WebP 图片');busy=true;try{const url=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(r.error);r.readAsDataURL(file);});insert(imageNode({type:'image',name:file.name||'截图',mime:file.type,data:url,crop:{x:0,y:0,w:1,h:1}}));}finally{busy=false;}}
$('#imageFile').onchange=async e=>{try{for(const file of e.target.files)await insertImage(file);}catch(error){notice(error.message,true);}e.target.value='';};
$('#rich').onpaste=async e=>{const sel=getSelection();if(sel.rangeCount&&$('#rich').contains(sel.anchorNode))savedRange=sel.getRangeAt(0).cloneRange();const images=[...e.clipboardData.items].filter(i=>i.kind==='file'&&i.type.startsWith('image/'));e.preventDefault();if(images.length){try{for(const item of images)await insertImage(item.getAsFile());}catch(error){notice(error.message,true);}}else{const text=e.clipboardData.getData('text/plain');insert(document.createTextNode(text));}};
function showCrop(){if(!selectedImage)return;const c=JSON.parse(selectedImage.dataset.part).crop;for(const key of ['x','y','w','h'])$(`[data-crop=${key}]`).value=Math.round(c[key]*100);}
for(const el of document.querySelectorAll('[data-crop]'))el.onchange=()=>{if(!selectedImage)return;const part=JSON.parse(selectedImage.dataset.part),next={};for(const key of ['x','y','w','h'])next[key]=Number($(`[data-crop=${key}]`).value)/100;if(Object.values(next).some(v=>!Number.isFinite(v))||next.x<0||next.y<0||next.w<=0||next.h<=0||next.x+next.w>1.000001||next.y+next.h>1.000001)return notice('裁剪位置必须在原图范围内',true);rememberRich();cropHistory.push(part.crop);part.crop=next;selectedImage.replaceWith(imageNode(part));selectedImage=[...$('#rich').querySelectorAll('img')].find(img=>img.dataset.part===JSON.stringify(part));selectedImage.classList.add('selected');showCrop();syncRich();};
$('#undoCrop').onclick=()=>{if(!selectedImage||!cropHistory.length)return;const part=JSON.parse(selectedImage.dataset.part);rememberRich();part.crop=cropHistory.pop();const image=imageNode(part);selectedImage.replaceWith(image);selectedImage=image;image.classList.add('selected');showCrop();syncRich();};
$('#removeImage').onclick=()=>{if(!selectedImage)return;rememberRich();selectedImage.remove();selectedImage=null;$('#cropTools').hidden=true;syncRich();};
async function openPaper(){if(!bridge)return notice('正在连接本机文件服务');if(busy)return notice('请等待当前操作完成',true);if(!confirmLeaving())return;const result=await bridge.openPaper();if(result.error)return notice(result.error,true);if(!result.success)return;try{const p=JSON.parse(result.project),questions=M.questions(p);project=p;qs=questions;data=M.create(qs,result.sha256);current=null;richHistory.clear();dirty=false;revision=0;$('#paperName').textContent=result.name;select(qs[0]);delivery();notice('已读取项目。答案仅保存到独立 .jyref 文件。');}catch(error){notice(error.message,true);}}
async function openExample(){
 if(!bridge)return notice('正在连接本机文件服务');
 if(busy)return notice('请等待当前操作完成',true);
 if(!confirmLeaving())return;
 busy=true;
 try{
  const result=await bridge.openExample();if(result.error)throw Error(result.error);
  const p=JSON.parse(result.project),questions=M.questions(p),next=M.decode(result.content,questions,result.sha256);
  project=p;qs=questions;data=next;current=null;richHistory.clear();dirty=false;revision=0;
  $('#paperName').textContent=result.name;
  busy=false;select(qs[0]);delivery();
  notice('演示示例 · 答案和评分规则均为虚构展示，非实际试卷答案。可自由试改；保存时另存副本，不覆盖内置示例。');
 }catch(error){notice(error.message,true);}finally{busy=false;}
}
async function openAnswer(){if(!bridge)return notice('正在连接本机文件服务');if(busy)return notice('请等待当前操作完成',true);if(!project)return notice('先打开原答题卡项目',true);if(!confirmLeaving())return;const result=await bridge.openAnswer();if(result.error)return notice(result.error,true);if(!result.success)return;try{const next=M.decode(result.content,qs,data.project_sha256);if(!await bridge.acceptAnswer(result.token))throw Error("答案文件打开状态失效");data=next;richHistory.clear();dirty=false;revision=0;select(qs[0]);delivery();notice(`已打开 ${result.name}`);}catch(error){notice(error.message,true);}}
async function save(as=false){if(!data)return notice('先打开原答题卡项目',true);if(busy)return;try{const errors=M.readiness(qs,data);const content=M.encode(data,qs),savedRevision=revision;busy=true;const result=await bridge.saveAnswer(content,as);if(result.error)return notice(result.error,true);if(!result.success)return;if(revision===savedRevision)dirty=false;notice(`${result.name} 已保存。${errors.length?'仍有待核对或待修正内容，不能标记为交付就绪：'+errors.slice(0,4).join('；'):'内容已核对；仅供本地实验，未经 ejgb 验证。'}`,!!errors.length);}catch(error){notice(error.message,true);}finally{busy=false;}}
$('#openExample').onclick=openExample;$('#startExample').onclick=openExample;$('#startPaper').onclick=openPaper;
$('#openPaper').onclick=openPaper;$('#openAnswer').onclick=openAnswer;$('#save').onclick=()=>save();$('#saveAs').onclick=()=>save(true);
window.referenceDesktop={state:()=>JSON.stringify({dirty,busy}),save:()=>save(),saveAs:()=>save(true),openPaper,openAnswer,openExample};
delivery();
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue='';}});
new QWebChannel(qt.webChannelTransport,channel=>{bridge=channel.objects.referenceFiles;if(window.__REFERENCE_EXAMPLE__)openExample();});
