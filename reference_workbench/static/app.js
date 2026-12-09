"use strict";
const $=selector=>document.querySelector(selector);
let project=null,questions=[],answers=Object.create(null),selectedId=null,selectedAsset=0;
let dirty=false, editRevision=0, importing=false;
const objectiveNames={single:"单选题",multi:"多选题",judge:"判断题"};
const subjectiveNames={fill:"填空题",short:"简答题",calculation:"计算题",drawing:"作图题",essay:"论述题",english_writing:"英语写作题",other:"其他题"};
const numerals=["零","一","二","三","四","五","六","七","八","九","十"];
function majorLabel(n){if(n<=10)return numerals[n];if(n<20)return"十"+(n>10?numerals[n-10]:"");const t=Math.floor(n/10),o=n%10;return numerals[t]+"十"+(o?numerals[o]:"");}
function parseQuestions(p){const out=[];let major=0,last=null,minor=0;const seen=new Set();
  for(const section of p.objective_sections||[]){const ids=section.question_ids||[];if(!ids.length)continue;major++;minor=0;for(const id of ids){minor++;push(id,section.kind,section.score_per_question,section.option_labels||[],true,minor,major);}}
  for(const q of p.subjective_questions||[]){if(q.kind!==last){major++;minor=0;last=q.kind;}minor++;push(q.id,q.kind,q.score,[],false,minor,major);}
  function push(id,kind,score,options,objective,n,m){if(typeof id!=="string"||!/^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(id)||["__proto__","constructor","prototype"].includes(id)||seen.has(id))throw new Error("项目包含无效或重复的题目 ID");seen.add(id);out.push({question_id:String(id),kind,score:validScore(score),options:options.map(String),objective,display_number:majorLabel(m)+n,section_label:(objectiveNames[kind]||subjectiveNames[kind]||"其他题")});}
  if(!out.length)throw new Error("项目中没有题目");return out;
}
function validScore(value){const n=Number(value);if(!Number.isFinite(n)||n<0||n>10000)throw new Error("题目分值无效");return n;}
function answerFor(id){return answers[id]||(answers[id]={choices:[],accepted_answers:[],text:"",assets:[],rubric:[],teacher_confirmed:false});}
function currentQuestion(){return questions.find(q=>q.question_id===selectedId);}
function isComplete(q){const a=answerFor(q.question_id);return q.objective?a.choices.length>0:Boolean(a.text.trim()||a.accepted_answers.length||a.assets.length);}
function refreshProgress(){const done=questions.filter(isComplete).length;$("#progressText").textContent=`已录入 ${done} / ${questions.length}`;$("#progressBar").style.width=`${done/questions.length*100}%`;}
function renderQuestionList(){const nav=$("#questionList");nav.replaceChildren();let lastSection="";for(const q of questions){if(q.section_label!==lastSection){const h=document.createElement("h4");h.textContent=q.section_label;h.style.cssText="margin:12px 8px 5px;color:#53677a;font-size:12px";nav.append(h);lastSection=q.section_label;}const b=document.createElement("button");b.type="button";b.className="question-button"+(q.question_id===selectedId?" active":"")+(isComplete(q)?" done":"");b.innerHTML=`<strong>${q.display_number}</strong><small>${q.score}分</small><span class="state">${isComplete(q)?"已录入":"未录入"}</span>`;b.addEventListener("click",()=>selectQuestion(q.question_id));nav.append(b);}refreshProgress();}
function selectQuestion(id){selectedId=id;selectedAsset=0;renderQuestionList();renderEditor();}
function renderEditor(){const q=currentQuestion(),a=answerFor(q.question_id);$("#sectionLabel").textContent=q.section_label;$("#questionTitle").textContent=`${q.display_number}（${q.score}分）`;$("#questionId").textContent=q.question_id;$("#confirmed").checked=a.teacher_confirmed;
  $("#objectiveEditor").hidden=!q.objective;$("#subjectiveEditor").hidden=q.objective;
  if(q.objective)renderOptions(q,a);else{$("#answerText").value=a.text;$("#acceptedAnswers").value=a.accepted_answers.join("\n");renderAssets();renderRubric();}}
function renderOptions(q,a){const host=$("#optionChoices");host.replaceChildren();for(const option of q.options){const label=document.createElement("label"),input=document.createElement("input");input.type=q.kind==="multi"?"checkbox":"radio";input.name="correctOption";input.value=option;input.checked=a.choices.includes(option);input.addEventListener("change",()=>{if(q.kind==="multi")a.choices=[...host.querySelectorAll("input:checked")].map(i=>i.value);else a.choices=[option];changed();});label.append(input,document.createTextNode(option));host.append(label);}}
function changed(message="已修改，请保存工作台文件", invalidate=true){dirty=true;editRevision++;if(invalidate){answerFor(selectedId).teacher_confirmed=false;$("#confirmed").checked=false;}renderQuestionList();$("#status").textContent=message;}
function readFile(file){return new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=()=>reject(r.error);r.readAsDataURL(file);});}
async function addImages(files) {
  const q=currentQuestion();
  if(!q||q.objective||importing)return;
  const owner=project, id=q.question_id, answer=answerFor(id);
  importing=true;
  let added=0;
  try {
    for(const file of [...files]) {
      if(!["image/png","image/jpeg","image/webp"].includes(file.type))throw new Error("只支持 PNG、JPEG、WebP");
      if(file.size>12*1024*1024)throw new Error("单张图片不能超过 12 MB");
      const data=await readFile(file), image=new Image();
      image.src=data;
      await image.decode();
      if(image.naturalWidth*image.naturalHeight>16000000)throw new Error("图片不能超过 1600 万像素");
      if(owner!==project)throw new Error("项目已切换，取消导入");
      answer.assets.push({name:file.name||"clipboard.png",mime:file.type,data,crop:{x:0,y:0,w:1,h:1}});
      answer.teacher_confirmed=false;dirty=true;editRevision++;added++;
    }
    setStatus(`已添加 ${added} 张图片，请保存工作台文件`);
  }catch(error){setStatus(`已添加 ${added} 张图片；${error.message}`,true);}
  finally{
    importing=false;
    if(owner===project){
      renderQuestionList();
      if(selectedId===id){selectedAsset=Math.max(0,answer.assets.length-1);renderAssets();$("#confirmed").checked=answer.teacher_confirmed;}
    }
  }
}
function renderAssets(){const a=answerFor(selectedId),host=$("#assetList");host.replaceChildren();a.assets.forEach((asset,index)=>{const card=document.createElement("button");card.type="button";card.className="asset-card"+(index===selectedAsset?" active":"");const img=document.createElement("img");img.src=asset.data;const name=document.createElement("span");name.textContent=asset.name||`图片${index+1}`;card.append(img,name);card.addEventListener("click",()=>{selectedAsset=index;renderAssets();});host.append(card);});
  const asset=a.assets[selectedAsset];$("#cropEditor").hidden=!asset;if(!asset)return;$("#cropName").textContent=asset.name;const image=$("#cropImage");image.onload=updateCropBox;image.src=asset.data;if(image.complete)requestAnimationFrame(updateCropBox);}
function updateCropBox(){const asset=answerFor(selectedId).assets[selectedAsset];if(!asset)return;const c=asset.crop,box=$("#cropBox");box.style.left=`${c.x*100}%`;box.style.top=`${c.y*100}%`;box.style.width=`${c.w*100}%`;box.style.height=`${c.h*100}%`;}
function renderRubric(){const q=currentQuestion(),a=answerFor(q.question_id),host=$("#rubricList");host.replaceChildren();a.rubric.forEach((point,index)=>{const row=document.createElement("div");row.className="rubric-row";const score=document.createElement("input");score.type="number";score.min="0";score.step="0.5";score.value=point.score;score.setAttribute("aria-label","评分点分值");const desc=document.createElement("input");desc.value=point.description;desc.placeholder="评分点说明";const del=document.createElement("button");del.type="button";del.textContent="×";score.addEventListener("input",()=>{point.score=Number(score.value)||0;updateRubricTotal();changed();});desc.addEventListener("input",()=>{point.description=desc.value;changed();});del.addEventListener("click",()=>{a.rubric.splice(index,1);renderRubric();changed();});row.append(score,desc,del);host.append(row);});updateRubricTotal();}
function updateRubricTotal(){const q=currentQuestion(),total=answerFor(q.question_id).rubric.reduce((s,p)=>s+(Number(p.score)||0),0),el=$("#rubricTotal");el.textContent=`评分点合计 ${total} / ${q.score} 分`;el.classList.toggle("warn",Math.abs(total-q.score)>.001&&total>0);}
function setStatus(text,error=false){$("#status").textContent=text;$("#status").style.color=error?"#bd2e2e":"";}
function installProject(p, qs, restored, name) {
  project=p;questions=qs;answers=restored;selectedId=qs[0].question_id;selectedAsset=0;
  dirty=false;editRevision++;
  $("#courseName").textContent=p.course_name||name;
  $("#paperMeta").textContent=`${p.school_name||""} · ${qs.length}题 · revision ${p.revision??"-"}`;
  $("#start").hidden=true;$("#workspace").hidden=false;$("#saveSession").hidden=false;
  renderQuestionList();renderEditor();setStatus("请使用“保存工作台”保存答案、图片与裁剪位置");
}
async function openProject(file) {
  if(importing){setStatus("请等待图片导入完成",true);return;}
  if(dirty&&!confirm("当前参考答案尚未保存工作台文件，继续打开将放弃这些编辑。是否继续？"))return;
  try {
    if(file.size>ReferenceSession.MAX_BYTES)throw new Error("文件不能超过 64 MB");
    const text=await file.text();
    if(file.name.toLowerCase().endsWith(".jyref")) {
      const restored=ReferenceSession.decode(text,parseQuestions);
      installProject(restored.project,restored.questions,restored.answers,file.name);
    }else{
      const p=JSON.parse(text.replace(/^\uFEFF/,""));
      if(!p||typeof p!=="object"||(p.schema_version||"1.0")!=="1.0")throw new Error("当前原型只支持 schema 1.0");
      const qs=parseQuestions(p);
      installProject(p,qs,Object.create(null),file.name);
    }
  }catch(error){const message="无法打开文件："+error.message;$("#startError").textContent=message;setStatus(message,true);}
}
function downloadBlob(blob, suffix) {
  const url=URL.createObjectURL(blob),link=document.createElement("a");
  link.href=url;link.download=((project.course_name||"reference-answer").replace(/[\\/:*?"<>|]/g,"").trim()||"reference-answer")+suffix;
  link.click();setTimeout(()=>URL.revokeObjectURL(url),10000);
}
function saveSession() {
  if(!project||importing){setStatus("请先打开项目并等待图片导入完成",true);return;}
  try {
    const text=ReferenceSession.encode(project,answers,questions);
    downloadBlob(new Blob([text],{type:"application/json"}),".jyref");
    // Browsers do not report whether a download was saved or cancelled.
    setStatus("工作台文件已交给浏览器下载，请确认 .jyref 已保存；关闭页面仍会提醒");
  }catch(error){setStatus(error.message,true);}
}

async function exportPackage() {
  if(!project||importing){setStatus("请等待图片导入完成",true);return;}
  const button=$("#exportPackage"), revision=editRevision;
  button.disabled=true;
  try {
    const snapshot=JSON.stringify({project,answers});
    const headers={"Content-Type":"application/json"};
    const check=await fetch("/api/check",{method:"POST",headers,body:snapshot});
    const report=await check.json();
    if(!check.ok)throw new Error(report.error||"校验失败");
    if(report.warnings.length&&!confirm("这是未接入 EasyGrade 的实验答案包。\n\n"+report.warnings.slice(0,12).join("\n")+
        (report.warnings.length>12?`\n……共 ${report.warnings.length} 项`:"")+"\n\n仍要导出供测试吗？")){
      setStatus("已取消导出，请先完善答案");return;
    }
    if(revision!==editRevision)throw new Error("校验期间答案已变更，请重新导出");
    const response=await fetch("/api/package",{method:"POST",headers,body:snapshot});
    if(!response.ok){const error=await response.json();throw new Error(error.error||"导出失败");}
    downloadBlob(await response.blob(),".jygrade");
    setStatus("实验答案包已交给浏览器下载；请另存 .jyref 以便继续编辑。EasyGrade 尚未接入。");
  }catch(error){setStatus(error.message,true);}
  finally{button.disabled=false;}
}

$("#projectFile").addEventListener("change",event=>event.target.files[0]&&openProject(event.target.files[0]));
$("#confirmed").addEventListener("change",event=>{answerFor(selectedId).teacher_confirmed=event.target.checked;changed("核对状态已修改，请保存工作台文件",false);});
$("#answerText").addEventListener("input",event=>{answerFor(selectedId).text=event.target.value;changed();});
$("#acceptedAnswers").addEventListener("input",event=>{answerFor(selectedId).accepted_answers=event.target.value.split(/\r?\n/).map(v=>v.trim()).filter(Boolean);changed();});
$("#answerImages").addEventListener("change",event=>{addImages(event.target.files);event.target.value="";});
$("#addRubric").addEventListener("click",()=>{answerFor(selectedId).rubric.push({score:0,description:""});renderRubric();changed();});
$("#resetCrop").addEventListener("click",()=>{const asset=answerFor(selectedId).assets[selectedAsset];asset.crop={x:0,y:0,w:1,h:1};updateCropBox();changed();});
$("#removeAsset").addEventListener("click",()=>{answerFor(selectedId).assets.splice(selectedAsset,1);selectedAsset=Math.max(0,selectedAsset-1);renderAssets();changed();});
$("#exportPackage").addEventListener("click",exportPackage);
const drop=$("#dropZone");for(const type of ["dragenter","dragover"]){drop.addEventListener(type,event=>{event.preventDefault();drop.classList.add("drag");});}for(const type of ["dragleave","drop"]){drop.addEventListener(type,event=>{event.preventDefault();drop.classList.remove("drag");});}drop.addEventListener("drop",event=>addImages(event.dataTransfer.files));
window.addEventListener("paste",event=>{if(!project||currentQuestion()?.objective)return;const files=[...event.clipboardData.items].filter(item=>item.kind==="file"&&item.type.startsWith("image/")).map(item=>item.getAsFile()).filter(Boolean);if(files.length){event.preventDefault();addImages(files);}});
$("#cropBox").addEventListener("pointerdown",event=>{const asset=answerFor(selectedId).assets[selectedAsset];if(!asset)return;event.preventDefault();const resize=event.target.tagName==="SPAN",start={...asset.crop,sx:event.clientX,sy:event.clientY,rect:$("#cropStage").getBoundingClientRect()};
  function move(e){const dx=(e.clientX-start.sx)/start.rect.width,dy=(e.clientY-start.sy)/start.rect.height;if(resize){asset.crop.w=Math.max(.04,Math.min(1-start.x,start.w+dx));asset.crop.h=Math.max(.04,Math.min(1-start.y,start.h+dy));}else{asset.crop.x=Math.max(0,Math.min(1-start.w,start.x+dx));asset.crop.y=Math.max(0,Math.min(1-start.h,start.y+dy));}updateCropBox();}
  function up(){window.removeEventListener("pointermove",move);window.removeEventListener("pointerup",up);changed();}window.addEventListener("pointermove",move);window.addEventListener("pointerup",up);});
fetch("/api/version").then(r=>r.json()).then(v=>{document.title=`参考答案工作台 ${v.version}`;}).catch(()=>{});



$("#saveSession").addEventListener("click",saveSession);
$("#openSession").addEventListener("change",event=>{const file=event.target.files[0];event.target.value="";if(file)openProject(file);});
window.addEventListener("beforeunload",event=>{if(dirty||importing){event.preventDefault();event.returnValue="";}});
window.addEventListener("resize",()=>{if(selectedId)updateCropBox();});
