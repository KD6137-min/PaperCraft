"use strict";
import {ProjectHistory} from "./history.js";
import {DesktopTour} from "./onboarding.js";
import {BrowserToolbar, browserTourBridge} from "./browser-toolbar.js";
import {watchWebUpdates} from "./updates.js";
import {DraftWriter, nativeStore} from "./drafts.js";
import {apiUrl} from "./api-path.js";
import {ensureBlanks, setFillTotal, setBlankScore, addBlank, removeBlank, toggleBlankBreak, resizeBlank, fillBoundaryChange, applyFillBoundary} from "./fill-editor.js";
import {addTiledPage, removeTiledQuestion, moveTiledFillGroup, tiledDragPosition, applyTiledBoundary} from "./tiled-editor.js";
import {normalizeQuestionScore, sectionScoreTotals, MIN_QUESTION_HEIGHTS, EDGE_SNAP_MM, boundaryResize, applyBoundaryResize, applyContinuationResize, freezeQuestionSlots, settlePinnedStarts, newQuestionId, questionGroups, displayNumbers as projectNumbers, insertQuestion, reorderQuestions, moveQuestion, adjacentQuestion, swapQuestion, previewSize, fitImageRect, initialImageRect, resizeImageRect} from "./editor-core.js";

const $ = (selector) => document.querySelector(selector);
const kinds = {fill:"填空题",short:"简答题",calculation:"计算题",drawing:"作图题",essay:"论述题",comprehensive:"综合题",english_writing:"英语作文题",other:"其他"};
const objectiveNames = {single:"单选题",multi:"多选题",judge:"判断题"};
const defaults = {fill:[2,14],short:[10,45],calculation:[10,58],drawing:[10,58],essay:[15,65],comprehensive:[20,65],english_writing:[15,65],other:[10,45]};
const minHeights = MIN_QUESTION_HEIGHTS;
let project = null;
const history = new ProjectHistory();
let nativeSaving = false;
let exportingPdf = false;
let webToolbar = null;
let webDocumentName = '未命名答题卡';
let nativeStateQueued = false;
let nativeStateSignature = '';
let inputSession = 0;
if(window.__PAPER_DESKTOP__)document.documentElement.classList.add('desktop-editor');
let drafts = null;
let draftStore = null;
let draftPending = false;
let selectedId = null;
let selectedBlankId = null;
let listDrag = null;
let suppressListClickUntil = 0;
let selectionVisible = false;
let lastResult = null;
let zoom = 100;
let dirty = false;
let projectEpoch = 0;
const desktopDownloads = new Map();
let rebuildingQuestionList = false;
let deferredQuestionListRender = false;
let renderTimer = null;
let renderSerial = 0;
let toastTimer = null;
let renderedRevision = null;
let cancelDrag = null;
let menuState = null;
let pendingRevealId = null;
let revealLastPage = false;
let cancelSidebarDrag = null;
const collapsedPanels = new Set();
const collapsedQuestionGroups = new Set();
const DEFAULT_SIDEBAR_WIDTH = 380;
let preferredSidebarWidth = DEFAULT_SIDEBAR_WIDTH;
let zoomDock = {edge:"right", ratio:0};
let cancelZoomDrag = null;
let suppressZoomClickUntil = 0;
let tourSelection=null;
let tourDemo=null;
const onboarding = new DesktopTour({
  bridge:window.__PAPER_DESKTOP__?window.__paperOnboardingBridge:Promise.resolve(browserTourBridge()),
  ready:()=>!!project && renderedRevision===project.revision && !nativeSaving && !draftPending && !$(".shell").inert && !exportingPdf && !desktopDownloads.size && !!$(".paper-page") && !document.querySelector('dialog[open]'),
  notify, changed:publishDesktopState,
  beforeStart:()=>{cancelDrag?.();tourSelection={selectedId,selectedBlankId,selectionVisible,menu:menuState,insertSide:$(".position-switch").dataset.position,insertKind:$("#newQuestionKind").value};closeActionCard();$("#autoLayoutConfirm").hidden=true;},
  prepareStep:prepareTourStep, activateStep:activateTourStep,
  afterFinish:()=>{
    clearTourTarget();tourDemo=null;closeActionCard();
    if(tourSelection){
      $(".position-switch").dataset.position=tourSelection.insertSide;
      document.querySelectorAll('[data-insert-position]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.insertPosition===tourSelection.insertSide)));
      $("#newQuestionKind").value=tourSelection.insertKind;$("#addQuestion").disabled=!tourSelection.insertKind;
      ({selectedId,selectedBlankId,selectionVisible}=tourSelection);renderQuestionList();drawSelection();if(tourSelection.menu)showActionCard(tourSelection.menu.id,tourSelection.menu.point);tourSelection=null;}
  },
});

function zoomDockBounds() {
  const workspace=$(".workspace"), canvas=$("#canvasScroll");
  return {width:workspace.clientWidth, height:workspace.clientHeight, inset:12,
    right:12+Math.max(0,canvas.offsetWidth-canvas.clientWidth),
    bottom:12+Math.max(0,canvas.offsetHeight-canvas.clientHeight)};
}

function positionZoomControls() {
  const bar=$(".zoom-controls"), bounds=zoomDockBounds();
  bar.dataset.dock=zoomDock.edge;
  const maxX=Math.max(bounds.inset,bounds.width-bounds.right-bar.offsetWidth);
  const maxY=Math.max(bounds.inset,bounds.height-bounds.bottom-bar.offsetHeight);
  bar.style.left=`${zoomDock.edge==="right" ? maxX : bounds.inset+zoomDock.ratio*(maxX-bounds.inset)}px`;
  bar.style.top=`${zoomDock.edge==="bottom" ? maxY : bounds.inset+zoomDock.ratio*(maxY-bounds.inset)}px`;
}

function saveZoomDock() {
  try { localStorage.setItem("jypaper.zoom-dock",JSON.stringify(zoomDock)); } catch { /* Optional preference. */ }
}

function bindZoomDock() {
  const bar=$(".zoom-controls"), grip=bar.querySelector(".zoom-grip");
  try {
    const saved=JSON.parse(localStorage.getItem("jypaper.zoom-dock"));
    if(saved && ["right","bottom"].includes(saved.edge) && Number.isFinite(saved.ratio))
      zoomDock={edge:saved.edge,ratio:Math.max(0,Math.min(1,saved.ratio))};
  } catch { /* The control also works without browser storage. */ }
  positionZoomControls();
  bar.addEventListener("click",event=>{
    if(Date.now()<suppressZoomClickUntil) { event.preventDefault(); event.stopImmediatePropagation(); }
  },true);
  bar.addEventListener("pointerdown",event=>{
    if(event.button!==0 || cancelDrag || cancelSidebarDrag || cancelZoomDrag) return;
    const original={...zoomDock}, startX=event.clientX, startY=event.clientY;
    const rect=bar.getBoundingClientRect(), grabX=(startX-rect.left)/rect.width, grabY=(startY-rect.top)/rect.height;
    let dragged=false;
    const move=e=>{
      if(e.pointerId!==event.pointerId) return;
      if(!dragged && Math.hypot(e.clientX-startX,e.clientY-startY)<6) return;
      if(!dragged) { dragged=true; bar.setPointerCapture(event.pointerId); closeActionCard(); bar.classList.add("dragging"); }
      e.preventDefault();
      const area=$(".workspace").getBoundingClientRect(), bounds=zoomDockBounds();
      const x=e.clientX-area.left, y=e.clientY-area.top;
      const rightDistance=Math.abs(bounds.width-x), bottomDistance=Math.abs(bounds.height-y);
      // Keep the group on an edge throughout the drag, with a small corner
      // dead zone to avoid rapid orientation changes at equal distances.
      if(rightDistance+10<bottomDistance) zoomDock.edge="right";
      else if(bottomDistance+10<rightDistance) zoomDock.edge="bottom";
      bar.dataset.dock=zoomDock.edge;
      const vertical=zoomDock.edge==="right";
      const length=vertical ? bounds.height-bounds.bottom-bar.offsetHeight-bounds.inset : bounds.width-bounds.right-bar.offsetWidth-bounds.inset;
      const offset=vertical ? y-grabY*bar.offsetHeight : x-grabX*bar.offsetWidth;
      zoomDock.ratio=Math.max(0,Math.min(1,(offset-bounds.inset)/Math.max(1,length)));
      positionZoomControls();
    };
    const cleanup=()=>{
      window.removeEventListener("pointermove",move); window.removeEventListener("pointerup",finish); window.removeEventListener("pointercancel",cancel);
      if(bar.hasPointerCapture(event.pointerId)) bar.releasePointerCapture(event.pointerId);
      bar.classList.remove("dragging"); cancelZoomDrag=null;
      if(dragged) suppressZoomClickUntil=Date.now()+250;
    };
    const finish=e=>{ if(e.pointerId!==event.pointerId) return; move(e); cleanup(); if(dragged) saveZoomDock(); };
    const cancel=()=>{ zoomDock=original; cleanup(); positionZoomControls(); };
    cancelZoomDrag=cancel;
    window.addEventListener("pointermove",move,{passive:false}); window.addEventListener("pointerup",finish); window.addEventListener("pointercancel",cancel);
  });
  grip.addEventListener("dblclick",()=>{ zoomDock={edge:"right",ratio:0}; positionZoomControls(); saveZoomDock(); });
  grip.addEventListener("keydown",event=>{
    if(!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown","Home"].includes(event.key)) return;
    event.preventDefault();
    if(event.key==="Home") zoomDock={edge:"right",ratio:0};
    else {
      const edge=["ArrowLeft","ArrowRight"].includes(event.key)?"bottom":"right";
      if(zoomDock.edge!==edge) zoomDock={edge,ratio:1};
      zoomDock.ratio=Math.max(0,Math.min(1,zoomDock.ratio+(["ArrowLeft","ArrowUp"].includes(event.key)?-.05:.05)));
    }
    positionZoomControls(); saveZoomDock();
  });
}

function sidebarLimits() { return {min:240, max:Math.max(240,Math.min(640,window.innerWidth-328))}; }
function applySidebarWidth(value) {
  const limits=sidebarLimits();
  const width=Math.round(Math.max(limits.min,Math.min(limits.max,value)));
  document.documentElement.style.setProperty("--sidebar-width",`${width}px`);
  const handle=$("#sidebarResize");
  handle.setAttribute("aria-valuenow",width);
  handle.setAttribute("aria-valuemin",limits.min);
  handle.setAttribute("aria-valuemax",limits.max);
  return width;
}
function saveSidebarWidth() {
  try { localStorage.setItem("jypaper.sidebar-width",String(preferredSidebarWidth)); } catch { /* Optional UI preference. */ }
}
function bindSidebarResize() {
  try {
    const stored=Number(localStorage.getItem("jypaper.sidebar-width"));
    if(Number.isFinite(stored) && stored>=240 && stored<=640) preferredSidebarWidth=stored;
  } catch { /* The editor also works with browser storage disabled. */ }
  applySidebarWidth(preferredSidebarWidth);
  const handle=$("#sidebarResize");
  handle.addEventListener("pointerdown",event => {
    if(event.button!==0 || cancelDrag) return;
    event.preventDefault(); closeActionCard();
    const startX=event.clientX, originalWidth=$(".sidebar").getBoundingClientRect().width;
    const originalPreference=preferredSidebarWidth;
    handle.setPointerCapture(event.pointerId);
    document.body.classList.add("resizing-sidebar");
    const move=e => { preferredSidebarWidth=applySidebarWidth(originalWidth+e.clientX-startX); };
    const finish=e => { move(e); cleanup(); saveSidebarWidth(); };
    const cancel=() => { preferredSidebarWidth=originalPreference; applySidebarWidth(originalWidth); cleanup(); };
    const cleanup=() => {
      handle.removeEventListener("pointermove",move); handle.removeEventListener("pointerup",finish); handle.removeEventListener("pointercancel",cancel);
      if(handle.hasPointerCapture(event.pointerId)) handle.releasePointerCapture(event.pointerId);
      document.body.classList.remove("resizing-sidebar"); cancelSidebarDrag=null;
    };
    cancelSidebarDrag=cancel;
    handle.addEventListener("pointermove",move); handle.addEventListener("pointerup",finish); handle.addEventListener("pointercancel",cancel);
  });
  handle.addEventListener("dblclick",() => { preferredSidebarWidth=applySidebarWidth(DEFAULT_SIDEBAR_WIDTH); saveSidebarWidth(); });
  handle.addEventListener("keydown",event => {
    if(!["ArrowLeft","ArrowRight","Home","End"].includes(event.key)) return;
    event.preventDefault(); closeActionCard();
    const limits=sidebarLimits(), current=$(".sidebar").getBoundingClientRect().width;
    const value=event.key==="Home"?limits.min:event.key==="End"?limits.max:current+(event.key==="ArrowRight"?16:-16);
    preferredSidebarWidth=applySidebarWidth(value); saveSidebarWidth();
  });
  window.addEventListener("resize",() => applySidebarWidth(preferredSidebarWidth));
}

const iconPaths = {
  new: '<path d="M14 3H5v18h14V8zM14 3v5h5M8 14h8M12 10v8"/>',
  folder: '<path d="M3 8V5h6l2 3h10v12H3zM3 11h18"/>',
  save: '<path d="M19 21H5a2 2 0 0 1-2-2V3h14l4 4v12a2 2 0 0 1-2 2ZM7 3v6h10M7 21v-8h10v8"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/>',
  'zoom-in': '<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6M7 10h6M10 7v6"/>',
  'zoom-out': '<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6M7 10h6"/>',
  up: '<path d="M12 20V4m-6 6 6-6 6 6"/>',
  down: '<path d="M12 4v16m-6-6 6 6 6-6"/>',
  left: '<path d="M20 12H4m6-6-6 6 6 6"/>',
  right: '<path d="M4 12h16m-6-6 6 6-6 6"/>',
  'plus': '<path d="M12 5v14M5 12h14"/>',
  'swap-up': '<path d="M8 20V5m-4 4 4-4 4 4M8 20h4a7 7 0 0 0 7-7V5m-3 3 3-3 3 3"/>',
  'swap-down': '<path d="M16 4v15m-4-4 4 4 4-4M16 4h-4a7 7 0 0 0-7 7v8m-3-3 3 3 3-3"/>',
  image: '<rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8" cy="8" r="1"/><path d="m3 17 5-5 4 4 4-7 5 8"/>',
  close: '<path d="m6 6 12 12M6 18 18 6"/>',
  trash: '<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7"/>',
};
function icon(name) { return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${iconPaths[name] || ""}</svg>`; }

function escapeHtml(value) { return String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"})[c]); }
function selectedQuestion() { return project?.subjective_questions.find(q => q.id === selectedId); }
function section(kind) { return project.objective_sections.find(s => s.kind === kind); }
function notify(message) { const el = $("#toast"); el.textContent = message; el.classList.add("show"); clearTimeout(toastTimer); toastTimer = setTimeout(() => el.classList.remove("show"), 2800); }
function recordHistory(label='修改答题卡',mergeKey=null) {
  history.push(project,label,mergeKey);dirty=history.dirty;publishDesktopState();
}
function markChanged(label='修改答题卡',mergeKey=null) { recordHistory(label,mergeKey); project.revision = (project.revision || 1) + 1; renderSerial++; renderSectionTotals(); updateMenuButtons(); drafts?.changed(project); scheduleRender(); }
function draftCommandReady(){return !!window.__PAPER_DESKTOP__ && !!drafts && !!draftStore && !nativeSaving && !draftPending && !desktopDownloads.size && !$('.shell')?.inert && !onboarding?.active && !document.querySelector('dialog[open]');}
function editorState() {
  // A hidden modal blocks editor commands, but must not block closing the app.
  const closeBusy=!project || !!$('.shell')?.inert || exportingPdf || desktopDownloads.size>0 || nativeSaving || draftPending;
  return {canRecoverDraft:draftCommandReady(),dirty,closeBusy,busy:closeBusy || !!document.querySelector('dialog[open]'),
    canUndo:history.canUndo,canRedo:history.canRedo,undoLabel:history.undoLabel,redoLabel:history.redoLabel,tour:!!onboarding?.active};
}
function publishDesktopState() {
  if(nativeStateQueued)return;
  nativeStateQueued=true;
  queueMicrotask(async()=>{
    nativeStateQueued=false;
    if(!window.__PAPER_DESKTOP__){webToolbar?.sync(editorState());document.title=webDocumentName+(dirty?' *':'')+' — 答题卡生成器';return;}
    try {
      const bridge=await window.__paperDesktopBridge;
      // A dialog can open/close while the native bridge is resolving. Send the
      // current state, never an earlier captured state that re-enables menus.
      const signature=JSON.stringify(editorState());
      if(bridge && signature!==nativeStateSignature){bridge.updateState(signature);nativeStateSignature=signature;}
    }
    catch { /* A missing native bridge must not discard edits. */ }
  });
}
async function desktopCall(method,...args) {
  const bridge=await window.__paperDesktopBridge;
  if(!bridge)throw new Error('本机文件服务未就绪');
  return new Promise((resolve,reject)=>{try {bridge[method](...args,resolve);}catch(error){reject(error);}});
}
async function askEditorConfirm(message,{title='确认操作',accept='继续'}={}) {
  if(!window.__PAPER_DESKTOP__)return window.confirm(message);
  const dialog=$('#editorConfirmDialog');
  if(dialog.open)return false;
  $('#editorConfirmTitle').textContent=title;
  $('#editorConfirmMessage').textContent=message;
  $('#editorConfirmAccept').textContent=accept;
  dialog.returnValue='cancel';
  const answer=new Promise(resolve=>{
    // Some Qt WebEngine builds close a method=dialog form without delivering a
    // reliable close event. Resolve on the actual button click/submit/cancel;
    // otherwise native New/Open can silently do nothing after confirmation.
    let settled=false;
    const form=dialog.querySelector('form');
    const finish=choice=>{
      if(settled)return;
      settled=true;
      dialog.removeEventListener('click',onClick);
      dialog.removeEventListener('cancel',onCancel);
      form.removeEventListener('submit',onSubmit);
      if(dialog.open)dialog.close(choice);
      publishDesktopState();
      resolve(choice==='confirm');
    };
    const onClick=event=>{
      const button=event.target.closest('button[value]');
      if(!button || !dialog.contains(button))return;
      event.preventDefault();finish(button.value);
    };
    const onSubmit=event=>{event.preventDefault();finish(event.submitter?.value || 'cancel');};
    const onCancel=event=>{event.preventDefault();finish('cancel');};
    dialog.addEventListener('click',onClick);
    dialog.addEventListener('cancel',onCancel);
    form.addEventListener('submit',onSubmit);
  });
  dialog.showModal();
  dialog.querySelector('[value="cancel"]').focus();
  publishDesktopState();
  return answer;
}
function restoreHistory(direction) {
  if(editorState().busy || onboarding?.active)return false;
  if(cancelDrag){cancelDrag();notify('已取消本次拖动');return true;}
  document.activeElement?.blur();history.breakGroup();
  const state=direction==='undo'?history.undo():history.redo();if(!state)return false;
  const revision=(project.revision||1)+1;
  clearTimeout(renderTimer);renderSerial++;
  project={...state,revision};renderedRevision=null;dirty=history.dirty;
  if(!selectedQuestion()){selectedId=null;selectionVisible=false;selectedBlankId=null;}
  closeActionCard();$('#autoLayoutConfirm').hidden=true;fillFields();
  drafts?.changed(project);publishDesktopState();scheduleRender(0);return true;
}
async function saveProjectFile(saveAs=false) {
  if(editorState().busy || onboarding?.active)return;
  document.activeElement?.blur();history.breakGroup();
  const content=JSON.stringify(project,null,2)+'\n',snapshot=history.capture(project),epoch=projectEpoch;
  if(!window.__PAPER_DESKTOP__){try{const name=fileName('.jypaper');download(new Blob([content],{type:'application/json'}),name,true);history.markSaved(snapshot);dirty=history.dirty;webDocumentName=name;notify('项目已交给浏览器下载，请确认文件已保存。');}finally{history.releaseSnapshot(snapshot);publishDesktopState();}return;}
  nativeSaving=true;publishDesktopState();
  try {
    const result=await desktopCall('saveProject',content,saveAs);
    if(result.success && epoch===projectEpoch){history.markSaved(snapshot);dirty=history.dirty;notify('项目已保存。');}
    else if(!result.success)notify(result.cancelled?'已取消保存，当前设计仍保留。':`保存失败：${result.error}`);
  } catch(error){notify(`保存失败：${error.message}`);}
  finally{nativeSaving=false;history.releaseSnapshot(snapshot);publishDesktopState();}
}
async function openNativeProject() {
  if(editorState().busy || onboarding?.active)return;
  document.activeElement?.blur();
  if(dirty && !await askEditorConfirm('当前项目尚未手动保存。打开其他项目之前会保存本机恢复草稿；建议先手动保存项目文件。确定继续？',{title:'打开其他项目',accept:'不保存项目并打开'}))return;
  nativeSaving=true;publishDesktopState();
  try {
    const result=await desktopCall('readProject');
    if(!result.success){if(!result.cancelled)notify(`打开失败：${result.error}`);return;}
    await replaceProject(JSON.parse(result.content));
    await desktopCall('acceptOpen',result.token);notify('项目已打开。');
  } catch(error){notify(`打开失败：${error.message}`);}
  finally{nativeSaving=false;publishDesktopState();}
}
function desktopCommand(command) {
  if(command==='recoverDraft'){
    if(!draftCommandReady())return false;
    document.activeElement?.blur();
    showRecovery();return true;
  }
  if(editorState().busy || onboarding?.active)return false;
  document.activeElement?.blur();
  if(command==='undo' || command==='redo')return restoreHistory(command);
  if(command==='save' || command==='saveAs'){saveProjectFile(command==='saveAs');return true;}
  if(command==='open'){if(window.__PAPER_DESKTOP__)openNativeProject();else $('#projectFile').click();return true;}
  if(command==='new'){$('#newProject').click();return true;}
  if(command==='pdf'){exportPdf();return true;}
  return false;
}
function scheduleRender(delay = 330) { clearTimeout(renderTimer); renderTimer = setTimeout(render, delay); }
function setStatus(value) { $("#status").textContent = value; }
function fileName(ext) { return (project.course_name || "未命名答题卡").replace(/[\\/:*?"<>|]/g, "_").slice(0, 50) + ext; }
function download(blob, name, projectSave=false) { const url = URL.createObjectURL(blob); if(window.__PAPER_DESKTOP__) desktopDownloads.set(url,{epoch:projectEpoch,revision:project?.revision,projectSave}); publishDesktopState(); const a = document.createElement("a"); a.href = url; a.download = name; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 60000); }
async function api(path, payload, headers = {}) { const response = await fetch(apiUrl(path), {method:"POST",headers:{"Content-Type":"application/json",...headers},body:JSON.stringify(payload)}); if (!response.ok) { const data = await response.json().catch(() => ({})); const error = new Error(data.error || `请求失败 (${response.status})`); error.status = response.status; error.issues = data.issues || []; throw error; } return response; }
function setBusy(busy) { $(".shell").inert = busy; if(busy) closeActionCard(); publishDesktopState(); }
function geometryReady() { if (renderedRevision === project?.revision) return true; notify("正在更新布局，请稍候再调整位置。"); return false; }

function fillFields() {
  document.querySelectorAll("[data-field]").forEach(el => { const value = project[el.dataset.field]; if (el.type === "checkbox") el.checked = !!value; else el.value = value ?? ""; });
  document.querySelectorAll("[data-nested]").forEach(el => { const [key, sub] = el.dataset.nested.split("."); const value = project[key]?.[sub]; if (el.type === "checkbox") el.checked = !!value; else el.value = value ?? ""; });
  renderObjectiveFields(); renderQuestionList(); renderQuestionEditor(); renderSectionTotals();
}

function renderSectionTotals() {
  const totals = sectionScoreTotals(project);
  $("#objectiveScoreTotal").textContent = totals.objective;
  $("#subjectiveScoreTotal").textContent = totals.subjective;
}

function renderObjectiveFields() {
  const active = project.objective_sections.filter(s => s.question_ids.length);
  $("#objectiveFields").innerHTML = active.map(s => `<div class="objective-item ${s.kind==="multi"?"has-options":""}"><span class="objective-title">${objectiveNames[s.kind]}</span><label><span class="objective-field-name">数量</span><input type="number" min="1" max="500" data-objective="${s.kind}" data-property="count" value="${s.question_ids.length}"></label>${s.kind==="multi"?`<label><span class="objective-field-name">选项</span><input type="number" min="2" max="8" step="1" aria-label="多选题选项数" data-objective="multi" data-property="options" value="${s.option_labels.length}"></label>`:""}<label><span class="objective-field-name">分值</span><input type="number" min="0" max="1000" step="0.5" data-objective="${s.kind}" data-property="score" value="${s.score_per_question}"></label><button class="remove-type" data-remove-objective="${s.kind}" title="删除${objectiveNames[s.kind]}" aria-label="删除${objectiveNames[s.kind]}">${icon("trash")}</button></div>`).join("") || '<div class="empty-state">可通过右上角添加题型</div>';
  $("#addObjectiveKind").innerHTML = '<option value="" selected disabled hidden>添加题型</option>' + project.objective_sections.map(s => `<option value="${s.kind}" ${s.question_ids.length ? "disabled" : ""}>${objectiveNames[s.kind]}${s.question_ids.length ? "（已添加）" : ""}</option>`).join("");

}

function displayNumbers() { return projectNumbers(project); }

function renderQuestionList() {
  // Replacing a focused number input resets its caret in Chromium. Keep the
  // actual element until editing ends; a preview may finish while it is open.
  if (document.activeElement?.matches("#questionList [data-question-score],#questionList [data-blank-score]")) {
    deferredQuestionListRender = true;
    return;
  }
  deferredQuestionListRender = false;
  const numbers = displayNumbers(), groups = questionGroups(project);
  $("#questionCount").textContent = `${project.subjective_questions.length} 题`;
  rebuildingQuestionList = true;
  $("#questionList").innerHTML = groups.map(group => {
    const firstId = escapeHtml(group.questions[0].id);
    const groupKey=group.questions[0].id, collapsed=collapsedQuestionGroups.has(groupKey);
    const groupScore=group.questions.reduce((sum,q)=>sum+q.score,0);
    return `<div class="major-row ${collapsed?'collapsed':''}" data-group="${firstId}"><div class="major-heading"><span class="major-number" draggable="true" data-major-start="${firstId}" title="第${group.label}大题；拖动调整整组顺序">${group.label}、${kinds[group.kind].replace(/题$/, "")}</span><span class="major-summary">${group.questions.length} 题 · ${groupScore} 分</span><button type="button" class="group-collapse-toggle" data-collapse-group="${escapeHtml(groupKey)}" aria-expanded="${!collapsed}" title="${collapsed?'展开':'折叠'}${kinds[group.kind]}">${collapsed?'展开':'折叠'}</button></div><div class="major-questions">${group.questions.map((q,index) => {
      const label = `${numbers[q.id]}·${kinds[q.kind].replace(/题$/, "")}·${q.score}分`;
      const blanks=q.kind==='fill'?ensureBlanks(q):[];
      const blankFields=blanks.length?`<div class="blank-scores">${blanks.map((b,i)=>`<label class="chip-score"><button type="button" data-select-blank="${escapeHtml(b.id)}" data-blank-question="${escapeHtml(q.id)}" title="选中第${i+1}空">第${i+1}空</button><input type="number" min="0" max="1000" step="1" data-blank-score="${escapeHtml(b.id)}" data-blank-question="${escapeHtml(q.id)}" value="${b.score}" aria-label="${numbers[q.id]} 第${i+1}空分值"><span>分</span></label>`).join('')}${blanks.some(b=>b.score===0)?'<span class="blank-score-warning">含0分空，请检查各空分值</span>':''}</div>`:'';
      return `<div class="question-row ${blanks.length?"fill-question-row":""} ${selectionVisible && selectedId === q.id ? "active" : ""}" role="group" draggable="true" data-select="${escapeHtml(q.id)}" title="${label}；拖动排序" aria-label="${label}"><button type="button" class="question-select" aria-label="选中${label}" title="点击题号选题；拖动小框排序"><span class="chip-number">${index+1}.</span></button><label class="chip-score">${blanks.length?"总分":""}<input type="number" min="0" max="1000" step="${blanks.length?1:.5}" data-question-score="${escapeHtml(q.id)}" value="${q.score}" aria-label="${numbers[q.id]} ${kinds[q.kind]}分值" title="直接修改分值；回车确认，Esc 取消"><span class="chip-score-unit">分</span></label>${blankFields}</div>`;
    }).join("")}</div></div>`;
  }).join("") || `<div class="empty-state">选择题型添加第一道主观题</div>`;
  rebuildingQuestionList = false;
}

function bindQuestionSorting() {
  const list = $("#questionList");
  const clearIndicators = () => list.querySelectorAll(".drop-before,.drop-after").forEach(el => el.classList.remove("drop-before","drop-after"));
  const cleanup = () => { clearIndicators(); list.querySelectorAll(".dragging").forEach(el => el.classList.remove("dragging")); listDrag = null; };
  const dropTarget = event => {
    const row = event.target.closest(".major-row");
    if (!row || !listDrag) return null;
    const group = questionGroups(project).find(g => g.questions[0].id === row.dataset.group);
    if (!group) return null;
    if (listDrag.type === "group") {
      const after = event.clientY > row.getBoundingClientRect().top + row.offsetHeight / 2;
      return {element:row, id:(after ? group.questions.at(-1) : group.questions[0]).id, after};
    }
    const chip = event.target.closest("[data-select]");
    if (chip) return {element:chip, id:chip.dataset.select, after:event.clientY > chip.getBoundingClientRect().top + chip.offsetHeight / 2};
    const atStart = !!event.target.closest("[data-major-start]");
    return {element:row, id:(atStart ? group.questions[0] : group.questions.at(-1)).id, after:!atStart};
  };
  list.addEventListener("dragstart", event => {
    const source = event.target.closest("[data-select],[data-major-start]");
    if (!source || event.target.closest("[data-question-score]") || source.contains(document.activeElement) && document.activeElement.matches("[data-question-score]") || !geometryReady()) { event.preventDefault(); return; }
    const group = questionGroups(project).find(g => g.questions[0].id === source.dataset.majorStart);
    listDrag = group ? {type:"group",ids:group.questions.map(q => q.id)} : {type:"question",ids:[source.dataset.select]};
    event.dataTransfer.setData("text/plain", listDrag.ids[0]); event.dataTransfer.effectAllowed = "move";
    source.classList.add("dragging"); closeActionCard();
  });
  list.addEventListener("dragover", event => {
    const target = dropTarget(event); if (!target) return;
    event.preventDefault(); event.dataTransfer.dropEffect = "move";
    clearIndicators(); target.element.classList.add(target.after ? "drop-after" : "drop-before");
    const scroll=$(".sidebar-scroll"), bounds=scroll.getBoundingClientRect();
    if(event.clientY<bounds.top+32) scroll.scrollTop-=18; else if(event.clientY>bounds.bottom-32) scroll.scrollTop+=18;
  });
  list.addEventListener("drop", event => {
    const target=dropTarget(event); if(!target) return;
    event.preventDefault(); const ids=listDrag.ids; cleanup(); suppressListClickUntil=Date.now()+250;
    try {
      if(reorderQuestions(project,allBlocks(),ids,target.id,target.after)) {
        selectedId=ids[0]; selectionVisible=true;
        renderQuestionList(); drawSelection(); markChanged(); notify("题序已更新，题号随之重排。");
      }
    } catch(error) { notify(error.message); }
  });
  list.addEventListener("dragend", () => { cleanup(); suppressListClickUntil=Date.now()+250; });
}

function renderQuestionEditor() {
  const q = selectedQuestion(); const el = $("#questionEditor");
  if (!q || !el) return;
  const score = $(".action-card [data-qfield=score]");
  if (score && score !== document.activeElement) score.value = q.score;
  const blankScore=$('.action-card [data-popup-blank-score]');
  if(blankScore){
    const blank=q.fill_blanks?.find(b=>b.id===selectedBlankId),visible=q.fill_blanks?.length>1 && !!blank;
    blankScore.closest('label').hidden=!visible;
    if(visible && blankScore!==document.activeElement)blankScore.value=blank.score;
  }
  const imageActions = $(".image-actions");
  if (imageActions) imageActions.innerHTML = q.stem_image?.data
    ? `<button class="remove-image-button" data-action="remove-image" title="仅删除题图，保留题目、分值和提示">${icon("trash")}<span>删除题图（保留本题）</span></button>` : "";
  el.className = "question-editor";
  if(q.kind==='fill') { el.innerHTML='<div class="fill-menu-help">点击填写线选中一个空；左右拖动选中空的边线可调整长度。</div>'; return; }
  el.innerHTML = `<label>题目提示<input data-qfield="hint" maxlength="100" value="${escapeHtml(q.hint || "")}"></label>${q.stem_image?.data ? `<label>图片宽度 · mm<input type="number" min="2" max="600" step="0.5" data-image-width value="${(currentBlock()?.stem_image_rect?.w || q.stem_image.rect?.[2] || 80).toFixed(1)}"></label>` : ""}`;
}

function selectQuestion(id, showCard = false, point = null) {
  const toggleOff = showCard && menuState?.id === id;
  selectedId = id; selectedBlankId=null; selectionVisible = true;
  renderQuestionList();
  drawSelection();
  if (showCard && !toggleOff) showActionCard(id, point);
  else closeActionCard();
}

// Selection-only guide callbacks: no editing command or project mutation.
function clearTourTarget(){document.querySelectorAll('[data-tour-target]').forEach(el=>el.removeAttribute('data-tour-target'));}
function prepareTourStep(step) {
  clearTourTarget();closeActionCard();
  if(!step.demo)return true;
  if(step.demo.startsWith('insert-')){
    if(step.demo==='insert-pick'){
      const row=$('#questionList .question-select');if(!row)return false;
      row.dataset.tourTarget='true';tourDemo={questionId:row.closest('.question-row').dataset.select};
    }
    return true;
  }
  const fill=step.demo.startsWith('fill');
  const q=project.subjective_questions.find(q=>(q.kind==='fill')===fill && document.querySelector(`.hit-block[data-id="${CSS.escape(q.id)}"]`));
  if(!q)return false;
  const block=document.querySelector(`.hit-block[data-id="${CSS.escape(q.id)}"]`);
  let target=block,blank=null;
  if(fill){const blanks=document.querySelectorAll(`.blank-hit[data-id="${CSS.escape(q.id)}"]`);blank=blanks[1]||blanks[0];if(!blank)return false;target=blank;}
  tourDemo={questionId:q.id,blankId:blank?.dataset.blank};
  if(step.demo.endsWith('pick')){
    selectionVisible=false;renderQuestionList();drawSelection();
  } else {
    selectedId=q.id;selectedBlankId=null;selectionVisible=true;renderQuestionList();drawSelection();
    if(step.demo==='short-menu'){
      block.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});showActionCard(q.id);return true;
    }
    if(step.demo==='short-drag'){
      target=block.closest('.paper-page').querySelector(`.boundary-hit[data-above="${CSS.escape(q.id)}"]:not(.start-edge-hit)`);
      if(!target)return false;
    }
  }
  target.dataset.tourTarget='true';return true;
}
function activateTourStep(step,detail={}){
  if(step.demo==='insert-side'){
    const value=detail.value;if(!['before','after'].includes(value))return false;
    $('.position-switch').dataset.position=value;
    document.querySelectorAll('[data-insert-position]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.insertPosition===value)));return true;
  }
  if(step.demo==='insert-kind'){
    if(!defaults[detail.value])return false;
    $('#newQuestionKind').value=detail.value;$('#addQuestion').disabled=false;return true;
  }
  if(step.demo==='insert-add')return true; // Demonstrate the trigger without inserting into a teacher's document.

  const q=project.subjective_questions.find(q=>q.id===tourDemo?.questionId);if(!q)return false;
  if(step.demo==='insert-pick'){selectQuestion(q.id);return true;}
  if(step.demo==='fill-pick')selectBlank(q.id,tourDemo.blankId);
  else {selectedId=q.id;selectedBlankId=null;selectionVisible=true;renderQuestionList();drawSelection();showActionCard(q.id);}
  return !!$('.action-card');
}

function selectBlank(questionId,blankId,point=null) {
  const group=questionGroups(project).find(group=>group.questions.some(q=>q.id===questionId));
  if(group) collapsedQuestionGroups.delete(group.questions[0].id);
  selectedId=questionId;selectedBlankId=blankId;selectionVisible=true;
  renderQuestionList();drawSelection();showActionCard(questionId,point);
}
function drawSelection() {
  document.querySelectorAll('.blank-hit').forEach(el=>el.classList.toggle('selected',selectionVisible && el.dataset.id===selectedId && el.dataset.blank===selectedBlankId));
  document.querySelectorAll('.fill-boundary').forEach(el=>el.classList.toggle('selected',selectionVisible && (el.dataset.owner===selectedId || el.dataset.below===selectedId)));
  document.querySelectorAll(".hit-block").forEach(el => el.classList.toggle("selected", selectionVisible && el.dataset.id === selectedId));
  document.querySelectorAll(".image-hit").forEach(el => el.classList.toggle("selected", selectionVisible && el.dataset.id === selectedId));
}

function closeActionCard() {
  document.querySelectorAll(".action-card").forEach(el => el.remove());
  menuState = null;
}

function showActionCard(id, point = null) {
  closeActionCard();
  const block = document.querySelector(`.hit-block[data-id="${CSS.escape(id)}"]`);
  if (!block) return;
  const bounds = block.getBoundingClientRect();
  menuState = {id, point:point || {x:bounds.right, y:bounds.top}};
  const card = document.createElement("div"); card.className = "action-card";
  card.setAttribute("role", "dialog"); card.setAttribute("aria-label", "题目布局调整");
  const button = (action, symbol, label, title, extra="") => `<button class="remote-button ${extra}" data-action="${action}" title="${title}" aria-label="${title}">${icon(symbol)}<span>${label}</span></button>`;
  const q=selectedQuestion(), fill=q.kind==='fill';
  card.classList.toggle('fill-action-card',fill);
  card.innerHTML = `<div class="image-actions"></div>
    <div class="remote-pad" aria-label="题目位置和分值">
      <label class="card-score">${fill?"本题分值":"分值"}<input type="number" min="0" max="1000" step="${fill?1:.5}" data-qfield="score" aria-label="本题分值"></label>
      ${fill?button("fill-up","up","上移","与上一道填空题交换位置","nav-prev"):button("prev","up","上一页","移到上一页右栏末尾","nav-prev")}
      ${fill?button("blank-delete","trash","删除此空","删除选中的空","nav-upload blank-delete-button"):button("image","image","上传题图","上传题图","nav-upload upload-button")}
      ${fill?`<label class="card-score blank-card-score" hidden>此空分值<input type="number" min="0" max="1000" step="1" data-popup-blank-score aria-label="此空分值"></label>`:button("left","left","左栏","移到左栏","nav-left")}
      <div class="remote-center"><strong data-card-number></strong><span data-card-blank></span></div>
      ${fill?button("blank-add","plus","新增一空","新增一空并重新均分本题总分","nav-right"):button("right","right","右栏","移到右栏","nav-right")}
      ${fill?button("blank-break","down","移到下一行","从选中的空开始换行","nav-break"):''}
      ${fill?button("fill-down","down","下移","与下一道填空题交换位置","nav-next"):button("next","down","下一页","移到下一页左栏","nav-next")}
      ${fill?`<div class="fill-page-actions"><button type="button" class="remote-button" data-action="fill-prev-page" title="将本题及本页前面的填空题移到上一页">${icon("up")}<span>上一页</span></button><button type="button" class="remote-button" data-action="fill-next-page" title="从本题开始的填空题移到下一页">${icon("down")}<span>下一页</span></button></div>`:''}
      ${button("delete","trash","删除本题","删除本题","nav-delete delete-button")}
      <div class="delete-confirm" role="alertdialog" aria-label="确认删除本题" hidden><p></p><div><button data-action="delete-cancel">取消</button><button data-action="delete-confirm">确定删除</button></div></div>
    </div>
    <div id="questionEditor"></div>`;
  document.body.append(card);
  renderQuestionEditor(); updateMenuButtons(); positionActionCard();
}

function positionActionCard() {
  const card = $(".action-card");
  if (!card || !menuState) return;
  const workspace = $(".workspace").getBoundingClientRect();
  const minX = Math.min(workspace.left + 8, window.innerWidth - card.offsetWidth - 8);
  card.style.left = `${Math.max(8, minX, Math.min(window.innerWidth-card.offsetWidth-8, menuState.point.x+12))}px`;
  card.style.top = `${Math.max(8, Math.min(window.innerHeight-card.offsetHeight-8, menuState.point.y+12))}px`;
}

function updateMenuButtons() {
  const card = $(".action-card"), q = selectedQuestion();
  if (!card) return;
  if (!q || menuState?.id !== q.id) { closeActionCard(); return; }
  const number = displayNumbers()[q.id];
  card.querySelector("[data-card-number]").textContent = number;
  const block = currentBlock(), ready = renderedRevision === project.revision && !!block;
  if(q.kind==='fill') {
    const blanks=ensureBlanks(q), index=blanks.findIndex(b=>b.id===selectedBlankId);
    card.querySelector('[data-card-blank]').textContent=index>=0?`第${index+1}空`:'';
    for(const [action,disabled] of [['fill-up',!adjacentQuestion(project,q.id,-1)],['fill-down',!adjacentQuestion(project,q.id,1)],['blank-add',blanks.length>=30],['blank-delete',index<0 || blanks.length===1],['blank-break',index<=0],['fill-prev-page',!project.web_tiling || !project.web_tiling.starts?.[q.id] || project.web_tiling.starts[q.id].page<=1],['fill-next-page',!project.web_tiling || !project.web_tiling.starts?.[q.id] || project.web_tiling.starts[q.id].page>=30]])card.querySelector(`[data-action="${action}"]`).disabled=!ready || disabled;
    const br=card.querySelector('[data-action="blank-break"]');
    br.querySelector('span').textContent=blanks[index]?.break_before?'取消此处换行':'移到下一行';
    return;
  }
  for (const action of ["prev","next","left","right","image"]) {
    const button = card.querySelector(`[data-action="${action}"]`);
    let disabled = !ready;
    if(["prev","next","left","right"].includes(action) && project.web_tiling && q.kind==="fill") disabled=true;
    if(action==="prev") disabled ||= block?.page_index === 1;
    if(action==="next") disabled ||= block?.page_index >= 30;
    if(action==="left") disabled ||= block?.column_id.endsWith("-L");
    if(action==="right") disabled ||= block?.column_id.endsWith("-R");
    button.disabled = disabled;
  }
}

function sizePages() {
  if (cancelDrag) return;
  const host = $("#pages"), style = getComputedStyle(host);
  const available = $("#canvasScroll").clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
  for (const page of host.children) {
    const size = previewSize(available,Number(page.dataset.width),Number(page.dataset.height),zoom);
    page.style.width = `${size.width}px`; page.style.height = `${size.height}px`;
  }
}

function rectStyle(rect, width, height) { return `left:${rect.x / width * 100}%;top:${rect.y / height * 100}%;width:${rect.w / width * 100}%;height:${rect.h / height * 100}%`; }
function drawPages(result) {
  const scroll = $("#canvasScroll"), oldX = scroll.scrollLeft, oldY = scroll.scrollTop;
  const host = $("#pages"); host.replaceChildren();
  for (const {layout, image} of result.pages) {
    const page = document.createElement("div"); page.className = "paper-page"; page.dataset.width = layout.width_mm; page.dataset.height = layout.height_mm;
    const img = document.createElement("img"); img.className = "paper-background"; img.src = image; img.alt = `第 ${layout.page_index} 页预览`; page.append(img);
    const label = document.createElement("div"); label.className = "page-label"; label.textContent = `第 ${layout.page_index} 页`; page.append(label);
    for (const block of layout.subjective_blocks) {
      const hit = document.createElement("div"); hit.className = "hit-block"; hit.dataset.id = block.question_id; hit.dataset.page = layout.page_index; hit.style.cssText = rectStyle(block.question_rect, layout.width_mm, layout.height_mm);
      hit.addEventListener("click", event => { event.stopPropagation(); selectQuestion(block.question_id, true, {x:event.clientX,y:event.clientY}); }); page.append(hit);
      for(const slot of block.fill_slots || []) {
        const blank=document.createElement('div');blank.className='blank-hit';blank.dataset.id=block.question_id;blank.dataset.blank=slot.id;
        blank.setAttribute('role','button');blank.tabIndex=0;blank.setAttribute('aria-label',`${displayNumbers()[block.question_id]} 第${slot.index+1}空`);
        blank.style.cssText=rectStyle(slot.rect,layout.width_mm,layout.height_mm);
        for(const edge of ['left','right']) {const handle=document.createElement('div');handle.className=`blank-edge blank-${edge}`;handle.dataset.edge=edge;blank.append(handle);}
        blank.addEventListener('click',event=>{event.stopPropagation();selectBlank(block.question_id,slot.id,{x:event.clientX,y:event.clientY});});
        blank.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();selectBlank(block.question_id,slot.id);}});
        blank.addEventListener('pointerdown',event=>startBlankDrag(event,blank,page,block,slot,layout));page.append(blank);
      }
      if (block.stem_image_rect) {
        const q = result.project.subjective_questions.find(q => q.id === block.question_id);
        const visual = document.createElement("div"); visual.className = "stem-visual"; visual.style.cssText = rectStyle(block.stem_image_rect, layout.width_mm, layout.height_mm);
        const stemImage = document.createElement("img"); stemImage.src = window.__PAPER_DESKTOP__ && /^local-image:[a-f0-9]{64}$/.test(q.stem_image.data) ? apiUrl('/api/local/images/'+q.stem_image.data.slice(12)) : `data:${q.stem_image.mime};base64,${q.stem_image.data}`; stemImage.alt = "题干图片"; visual.append(stemImage); page.append(visual);
        const imageHit = document.createElement("div"); imageHit.className = "image-hit"; imageHit.dataset.id = block.question_id; imageHit.style.cssText = rectStyle(block.stem_image_rect, layout.width_mm, layout.height_mm);
        for (const corner of ["nw","ne","sw","se"]) { const handle = document.createElement("div"); handle.className = `image-handle ${corner}`; handle.dataset.corner = corner; imageHit.append(handle); }
        imageHit.addEventListener("pointerdown", event => startImageDrag(event, imageHit, visual, page, block, layout));
        page.append(imageHit);
      }
    }
    for(const block of result.pages.flatMap(item=>item.layout.subjective_blocks).flatMap(b=>
      (b.continuations || (b.continuation?[b.continuation]:[])).map(part=>({...b,continuation:part})))) {
      if(block.continuation?.page_index!==layout.page_index) continue;
      const continuation=document.createElement("div"); continuation.className="hit-block";
      continuation.dataset.id=block.question_id; continuation.dataset.page=layout.page_index;
      continuation.dataset.continuation="true";
      continuation.title=`（续第${block.minor_number}题）`;
      continuation.setAttribute("aria-label",`${displayNumbers()[block.question_id]}${continuation.title}`);
      continuation.style.cssText=rectStyle(block.continuation.question_rect,layout.width_mm,layout.height_mm);
      continuation.addEventListener("click",event=>{event.stopPropagation(); selectQuestion(block.question_id,true,{x:event.clientX,y:event.clientY});});
      page.append(continuation);
      if(project.web_tiling) continue;
      const end=block.continuation.question_rect;
      const continuationColumn=layout.columns.find(col=>col.column_id===block.continuation.column_id);
      const handle=document.createElement("div"); handle.className="boundary-hit continuation-end-hit";
      handle.dataset.continuationId=block.question_id;
      const hitY=Math.min(end.y+end.h,continuationColumn.rect.y+continuationColumn.rect.h-2);
      handle.style.cssText=`left:${(end.x+7)/layout.width_mm*100}%;width:${(end.w-14)/layout.width_mm*100}%;top:${hitY/layout.height_mm*100}%`;
      handle.title="上下拖动调整续答区下沿";
      handle.addEventListener("pointerdown",event=>startContinuationDrag(event,handle,page,layout,block));
      handle.addEventListener("click",event=>event.stopPropagation());
      page.append(handle);
    }
    if(project.web_tiling) addTiledHandles(page,layout,result);
    else addBoundaryHandles(page, layout);
    host.append(page);
  }
  sizePages(); scroll.scrollLeft = oldX; scroll.scrollTop = oldY; drawSelection();
}

function addTiledHandles(page,layout,result) {
  const questions=project.subjective_questions;
  const blocks=result.pages.flatMap(item=>item.layout.subjective_blocks);
  const seen=new Map();
  const add=(block,part,nextId,y,kind,boundaryY=y)=>{
    const column=(part.page_index-1)*2+(part.column_id.endsWith('-R')?1:0);
    const key=`${column}:${y.toFixed(4)}:${nextId}`;
    if(seen.has(key)) {
      if(kind==='top') {seen.get(key).classList.add('start-edge-hit');seen.get(key).dataset.start=block.question_id;}
      return;
    }
    const rect=part.question_rect;
    const handle=document.createElement('div');
    handle.className=`boundary-hit tiled-boundary-hit ${kind==='top'?'start-edge-hit':''} ${kind==='continuation'?'continuation-end-hit':''}`;
    seen.set(key,handle);
    handle.dataset.above=block.question_id;
    handle.dataset.below=nextId || '';
    if(kind==='top') handle.dataset.start=block.question_id;
    if(kind==='continuation') handle.dataset.continuationId=block.question_id;
    const geometry=project.web_tiling.columns[column];
    const visualY=Math.min(y,geometry.bottom-1.5);
    handle.style.cssText=`left:${(rect.x+7)/layout.width_mm*100}%;width:${(rect.w-14)/layout.width_mm*100}%;top:${visualY/layout.height_mm*100}%`;
    if(block.kind==='fill'){handle.classList.add('fill-boundary');handle.dataset.owner=block.question_id;}
    handle.title=nextId?'拖动分界线分配相邻题目的空间':'拖动下沿收回末尾续答空间';
    handle.addEventListener('pointerdown',event=>startTiledDrag(event,handle,page,layout,selectedId===nextId?selectedId:block.question_id,nextId,column,boundaryY,y-boundaryY));
    handle.addEventListener('click',event=>event.stopPropagation());
    page.append(handle);
  };
  for(const block of blocks) {
    const i=questions.findIndex(q=>q.id===block.question_id), next=questions[i+1];
    const primary={page_index:block.page_index,column_id:block.column_id,question_rect:block.question_rect};
    if(primary.page_index===layout.page_index) {
      if(i>0) {
        const start=project.web_tiling.starts[block.question_id];
        // The visible question starts below its section heading. Drag this edge,
        // while moving the logical boundary and heading together.
        add(block,primary,block.question_id,primary.question_rect.y,'top',start.y);
      }
      add(block,primary,next?.id || null,block.question_rect.y+block.question_rect.h,'bottom');
    }
    for(const part of block.continuations || []) {
      if(part.page_index===layout.page_index)
        add(block,part,next?.id || null,part.question_rect.y+part.question_rect.h,'continuation');
    }
  }
}

async function commitFillEdit(edit,message) {
  if(!geometryReady())return false;
  const candidate=structuredClone(project);
  const point=menuState?.point;
  try {edit(candidate);} catch(error){notify(error.message);return false;}
  candidate.revision=(candidate.revision || 1)+1;
  clearTimeout(renderTimer);renderSerial++;setBusy(true);
  try {
    const result=await (await api('/api/render',candidate)).json();
    acceptResult(result,{record:message || '修改填空题'});
    if(selectedQuestion())showActionCard(selectedId,point);
    const zero=selectedQuestion()?.fill_blanks?.some(b=>b.score===0);
    notify(message+(zero?' 存在0分空，请检查各空分值。':''));return true;
  } catch(error){notify(`调整未生效，已保留原布局：${error.message}`);return false;}
  finally {setBusy(false);}
}

function startBlankDrag(event,element,page,block,slot,layout) {
  const edge=event.target.dataset.edge;
  if(event.button!==0 || !edge || selectedBlankId!==slot.id || !geometryReady() || cancelDrag)return;
  event.preventDefault();event.stopPropagation();closeActionCard();
  const start=event.clientX, original=element.style.cssText;
  let delta=0, changed=false;
  element.setPointerCapture(event.pointerId);
  const update=move=>{
    delta=(move.clientX-start)*layout.width_mm/page.clientWidth;
    const q=structuredClone(selectedQuestion()),preview=resizeBlank(q,block.fill_slots,slot.id,edge,delta);
    changed=Math.abs(preview.x-slot.x)>.05 || Math.abs(preview.w-slot.w)>.05;
    element.style.cssText=rectStyle({...slot.rect,x:preview.x,w:preview.w},layout.width_mm,layout.height_mm);
  };
  const cleanup=()=>{
    element.removeEventListener('pointermove',update);element.removeEventListener('pointerup',finish);element.removeEventListener('pointercancel',cancel);
    if(element.hasPointerCapture(event.pointerId))element.releasePointerCapture(event.pointerId);cancelDrag=null;
  };
  const finish=move=>{update(move);cleanup();element.style.cssText=original;
    if(changed)commitFillEdit(candidate=>resizeBlank(candidate.subjective_questions.find(q=>q.id===block.question_id),block.fill_slots,slot.id,edge,delta),'已调整填写线长度。');
  };
  const cancel=()=>{cleanup();element.style.cssText=original;};cancelDrag=cancel;
  element.addEventListener('pointermove',update);element.addEventListener('pointerup',finish);element.addEventListener('pointercancel',cancel);
}

function startTiledDrag(event,handle,page,layout,id,nextId,column,startY,visualOffset=0) {
  if(event.button!==0 || cancelDrag || !geometryReady()) return;
  event.preventDefault(); event.stopPropagation(); selectQuestion(id);
  const originalY=event.clientY;
  const guide=document.createElement('div'); guide.className='boundary-guide';
  guide.style.cssText=handle.style.cssText;
  const label=document.createElement('span'); guide.append(label); page.append(guide);
  let change=null, moved=false, snapped=null;
  handle.setPointerCapture(event.pointerId);
  document.body.classList.add('resizing-question');
  const update=move=>{
    const delta=(move.clientY-originalY)*layout.height_mm/page.clientHeight;
    moved ||= Math.abs(delta)>.5;
    let raw=startY+delta;
    // Four millimetres of release hysteresis prevents edge flicker.
    if(snapped!==null && Math.abs(raw-snapped)<16) raw=snapped;
    try {
      change=fillBoundaryChange(project,allBlocks(),nextId,raw) || tiledDragPosition(project,nextId,column,raw);
      const geometry=project.web_tiling.columns[column];
      snapped=change.y===geometry.top?geometry.top:change.y===geometry.bottom?geometry.bottom:null;
      guide.style.top=`${Math.min(change.y+visualOffset,geometry.bottom-1.5)/layout.height_mm*100}%`;
      label.textContent=change.label;
    } catch(error) {change=null; label.textContent=error.message;}
  };
  const cleanup=()=>{
    handle.removeEventListener('pointermove',update);handle.removeEventListener('pointerup',finish);
    handle.removeEventListener('pointercancel',cancel);
    if(handle.hasPointerCapture(event.pointerId))handle.releasePointerCapture(event.pointerId);
    guide.remove();document.body.classList.remove('resizing-question');cancelDrag=null;
  };
  const finish=async move=>{
    update(move);cleanup();if(!moved || !change)return;
    const candidate=structuredClone(project);
    if(change.before)applyFillBoundary(candidate,allBlocks(),change);
    else applyTiledBoundary(candidate,nextId,change.position);
    candidate.revision=(candidate.revision || 1)+1;
    clearTimeout(renderTimer);renderSerial++;setBusy(true);
    try {
      const result=await (await api('/api/render',candidate)).json();
      acceptResult(result,{record:'调整题目边缘'});
    } catch(error) {notify(error.message);}
    finally {setBusy(false);}
  };
  const cancel=()=>cleanup();cancelDrag=cancel;
  handle.addEventListener('pointermove',update);handle.addEventListener('pointerup',finish);
  handle.addEventListener('pointercancel',cancel);
}

function startContinuationDrag(event,handle,page,layout,block) {
  if(event.button!==0 || cancelDrag || !geometryReady()) return;
  event.preventDefault(); event.stopPropagation(); selectQuestion(block.question_id);
  const rect=block.continuation.question_rect, startY=event.clientY;
  const column=layout.columns.find(col=>col.column_id===block.continuation.column_id);
  // The next question yields its spare area first, then flows to the next
  // column. Its current top edge must not cap this question's lower edge.
  const maxHeight=Math.max(rect.h,column.rect.y+column.rect.h-rect.y);
  const scroll=$("#canvasScroll"), scrollX=scroll.scrollLeft, scrollY=scroll.scrollTop;
  const guide=document.createElement("div"); guide.className="boundary-guide"; guide.style.cssText=handle.style.cssText;
  const label=document.createElement("span"); guide.append(label); page.append(guide);
  let height=rect.h;
  handle.setPointerCapture(event.pointerId); handle.classList.add("dragging");
  document.body.classList.add("resizing-question");
  const update=move=>{
    move.preventDefault();
    const delta=(move.clientY-startY)*layout.height_mm/page.clientHeight;
    const raw=rect.h+delta;
    height=raw<=EDGE_SNAP_MM?0:Math.abs(raw-maxHeight)<=EDGE_SNAP_MM?maxHeight:
      Math.round(Math.max(16,Math.min(maxHeight,raw))*2)/2;
    guide.style.top=`${(rect.y+height)/layout.height_mm*100}%`;
    label.textContent=height===0?"已吸附栏首 · 收回续答区":`续答区 ${height.toFixed(1)} mm`;
    scroll.scrollLeft=scrollX; scroll.scrollTop=scrollY;
  };
  const cleanup=()=>{
    handle.removeEventListener("pointermove",update); handle.removeEventListener("pointerup",finish);
    handle.removeEventListener("pointercancel",cancel);
    if(handle.hasPointerCapture(event.pointerId)) handle.releasePointerCapture(event.pointerId);
    handle.classList.remove("dragging"); document.body.classList.remove("resizing-question");
    guide.remove(); cancelDrag=null;
  };
  const finish=move=>{
    update(move); cleanup();
    if(Math.abs(height-rect.h)<0.01) return;
    applyContinuationResize(project,allBlocks(),block.question_id,height);
    markChanged();
  };
  const cancel=()=>cleanup();
  cancelDrag=cancel; update(event);
  handle.addEventListener("pointermove",update); handle.addEventListener("pointerup",finish);
  handle.addEventListener("pointercancel",cancel);
}

function addBoundaryHandles(page, layout) {
  for (const column of layout.columns) {
    const blocks=layout.subjective_blocks.filter(b=>b.column_id===column.column_id).sort((a,b)=>a.question_rect.y-b.question_rect.y);
    const columnBottom=column.rect.y+column.rect.h;
    const add = (y, above, below) => {
      if(y<=column.rect.y+0.5 || y>column.rect.y+column.rect.h+0.5) return;
      const handle=document.createElement("div"); handle.className="boundary-hit";
      handle.dataset.above=above.question_id; handle.dataset.below=below?.question_id || "";
      const hitY=Math.min(y,column.rect.y+column.rect.h-2);
      handle.style.cssText=`left:${(column.rect.x+7)/layout.width_mm*100}%;width:${(column.rect.w-14)/layout.width_mm*100}%;top:${hitY/layout.height_mm*100}%`;
      handle.title="上下拖动调整题目高度";
      handle.addEventListener("pointerdown",event=>startBoundaryDrag(event,handle,page,layout,y,above.question_id,below?.question_id,columnBottom));
      handle.addEventListener("click",event=>event.stopPropagation());
      page.append(handle);
    };
    blocks.forEach((block,index)=>{
      const next=blocks[index+1], bottom=block.question_rect.y+block.question_rect.h;
      if(index===0 && previousExtensionTarget(block)) {
        const topHandle=document.createElement("div");
        topHandle.className="boundary-hit start-edge-hit";
        topHandle.dataset.start=block.question_id;
        topHandle.style.cssText=`left:${(column.rect.x+7)/layout.width_mm*100}%;width:${(column.rect.w-14)/layout.width_mm*100}%;top:${block.question_rect.y/layout.height_mm*100}%`;
        topHandle.title="上下拖动调整题目上沿";
        topHandle.addEventListener("pointerdown",event=>startTopDrag(event,topHandle,page,layout,block));
        topHandle.addEventListener("click",event=>event.stopPropagation());
        page.append(topHandle);
      }
      add(bottom,block,next);
      // A major-section heading may separate the two blocks: both inner edges
      // control the same division, with the heading moving with the lower block.
      if(next && next.question_rect.y-bottom>0.01) add(next.question_rect.y,block,next);
    });
  }
}

function previousExtensionTarget(block) {
  const index=project.subjective_questions.findIndex(item=>item.id===block.question_id);
  if(index<=0) return null;
  const previous=project.subjective_questions[index-1];
  const previousBlock=allBlocks().get(previous.id);
  if(!previousBlock) return null;
  const order=(pageIndex,columnId)=>(pageIndex-1)*2+(columnId.endsWith("-R")?1:0);
  const currentOrder=order(block.page_index,block.column_id);
  const previousOrder=previousBlock.continuation
    ?order(previousBlock.continuation.page_index,previousBlock.continuation.column_id)
    :order(previousBlock.page_index,previousBlock.column_id);
  if(previousBlock.continuation && previousOrder!==currentOrder) return null;
  if(previousOrder!==currentOrder && previousOrder+1!==currentOrder) return null;
  return {previous,previousBlock};
}

function startTopDrag(event,handle,page,layout,block) {
  if(event.button!==0 || cancelDrag || !geometryReady()) return;
  const target=previousExtensionTarget(block);
  if(!target) return;
  event.preventDefault(); event.stopPropagation(); selectQuestion(block.question_id);
  const {previous,previousBlock}=target;
  const initial=Number(previousBlock.continuation?.question_rect.h || 0), startY=event.clientY;
  const column=layout.columns.find(item=>item.column_id===block.column_id);
  const scroll=$("#canvasScroll"), scrollX=scroll.scrollLeft, scrollY=scroll.scrollTop;
  const guide=document.createElement("div"); guide.className="boundary-guide"; guide.style.cssText=handle.style.cssText;
  const label=document.createElement("span"); guide.append(label); page.append(guide);
  let gap=initial;
  handle.setPointerCapture(event.pointerId); handle.classList.add("dragging");
  document.body.classList.add("resizing-question");
  const update=move=>{
    move.preventDefault();
    const delta=(move.clientY-startY)*layout.height_mm/page.clientHeight;
    gap=Math.round(Math.max(0,Math.min(200,initial+delta))*2)/2;
    const targetTop=block.question_rect.y+delta;
    if(targetTop<=column.rect.y+2+EDGE_SNAP_MM) gap=0;
    else if(gap<16) gap=16;
    guide.style.top=`${(block.question_rect.y+gap-initial)/layout.height_mm*100}%`;
    label.textContent=gap?`上方作为前题续答 ${gap.toFixed(1)} mm`:"已吸附栏首 · 前题回到上一栏";
    scroll.scrollLeft=scrollX; scroll.scrollTop=scrollY;
  };
  const cleanup=()=>{
    handle.removeEventListener("pointermove",update); handle.removeEventListener("pointerup",finish);
    handle.removeEventListener("pointercancel",cancel);
    if(handle.hasPointerCapture(event.pointerId)) handle.releasePointerCapture(event.pointerId);
    handle.classList.remove("dragging"); document.body.classList.remove("resizing-question");
    guide.remove(); cancelDrag=null;
  };
  const finish=move=>{
    update(move); cleanup();
    if(Math.abs(gap-initial)<0.01) return;
    applyContinuationResize(project,allBlocks(),previous.id,gap);
    markChanged();
  };
  const cancel=()=>cleanup();
  cancelDrag=cancel; update(event);
  handle.addEventListener("pointermove",update); handle.addEventListener("pointerup",finish);
  handle.addEventListener("pointercancel",cancel);
}

function startBoundaryDrag(event, handle, page, layout, y, aboveId, belowId, columnBottom) {
  if(event.button!==0 || cancelDrag || !geometryReady()) return;
  event.preventDefault(); event.stopPropagation();
  selectQuestion(aboveId);
  const blocks=allBlocks(), startY=event.clientY;
  const aboveBlock=blocks.get(aboveId);
  const column=layout.columns.find(item=>item.column_id===aboveBlock.column_id);
  const firstInColumn=layout.subjective_blocks
    .filter(item=>item.column_id===aboveBlock.column_id)
    .sort((a,b)=>a.question_rect.y-b.question_rect.y)[0]?.question_id===aboveId;
  const ghostBefore=lastResult.pages.some(item=>item.layout.subjective_blocks.some(candidate=>
    candidate.continuation?.column_id===aboveBlock.column_id &&
    candidate.continuation?.page_index===aboveBlock.page_index &&
    candidate.continuation.question_rect.y<aboveBlock.question_rect.y));
  const snapBackAction=column.column_id.endsWith("-R")?"left":
    aboveBlock.page_index>1?"prev":null;
  const canSnapBack=!!belowId && firstInColumn && !ghostBefore && !!snapBackAction;
  const scroll=$("#canvasScroll"), scrollX=scroll.scrollLeft, scrollY=scroll.scrollTop;
  const guide=document.createElement("div"); guide.className="boundary-guide";
  guide.style.cssText=handle.style.cssText;
  const label=document.createElement("span"); guide.append(label); page.append(guide);
  let change=boundaryResize(project,blocks,aboveId,belowId,0,columnBottom);
  let snapBack=false;
  handle.setPointerCapture(event.pointerId); handle.classList.add("dragging");
  document.body.classList.add("resizing-question");
  const update=move=>{
    move.preventDefault();
    const delta=(move.clientY-startY)*layout.height_mm/page.clientHeight;
    snapBack=canSnapBack && y+delta<=column.rect.y+2+EDGE_SNAP_MM;
    change=boundaryResize(project,blocks,aboveId,belowId,delta,columnBottom);
    guide.style.top=`${(snapBack?column.rect.y+2:y+change.delta)/layout.height_mm*100}%`;
    label.textContent=snapBack?"已吸附栏首 · 上题回到上一栏":change.snapEnd?"已吸附栏底 · 后题顺延":change.continuation
      ? `本栏 ${change.continuation.primary_height_mm.toFixed(1)} / 续答 ${change.continuation.continuation_height_mm.toFixed(1)} mm`
      : `题高 ${Object.values(change.displayHeights || change.heights)[0].toFixed(1)} mm`;
    scroll.scrollLeft=scrollX; scroll.scrollTop=scrollY;
  };
  const cleanup=()=>{
    handle.removeEventListener("pointermove",update); handle.removeEventListener("pointerup",finish); handle.removeEventListener("pointercancel",cancel);
    if(handle.hasPointerCapture(event.pointerId)) handle.releasePointerCapture(event.pointerId);
    handle.classList.remove("dragging"); document.body.classList.remove("resizing-question"); guide.remove(); cancelDrag=null;
  };
  const finish=move=>{
    update(move); cleanup();
    if(snapBack) { moveSlot(snapBackAction,{whole:true,showMenu:false}); return; }
    if(applyBoundaryResize(project,blocks,change)) { renderQuestionList(); markChanged(); }
  };
  const cancel=()=>cleanup();
  cancelDrag=cancel; update(event);
  handle.addEventListener("pointermove",update); handle.addEventListener("pointerup",finish); handle.addEventListener("pointercancel",cancel);
}

function startImageDrag(event, element, visual, page, block, layout) {
  if (event.button !== 0 || !geometryReady()) return;
  event.preventDefault(); event.stopPropagation();
  const wasOpen = menuState?.id === block.question_id;
  selectQuestion(block.question_id);
  const q = selectedQuestion(), source = block.stem_image_rect, original = [source.x-block.question_rect.x, source.y-block.question_rect.y, source.w, source.h];
  const corner = event.target.dataset.corner;
  const startX = event.clientX, startY = event.clientY;
  const pageRect = block.question_rect;
  const savedRect = q.stem_image.rect;
  const scroll = $("#canvasScroll"), scrollX = scroll.scrollLeft, scrollY = scroll.scrollTop;
  let changed = false;
  element.classList.add("dragging"); element.setPointerCapture(event.pointerId);
  const paint = rect => { const style = rectStyle({x:pageRect.x+rect[0],y:pageRect.y+rect[1],w:rect[2],h:rect[3]},layout.width_mm,layout.height_mm); element.style.cssText = style; visual.style.cssText = style; };
  const update = move => {
    move.preventDefault();
    const dx = (move.clientX - startX) * layout.width_mm / page.clientWidth;
    const dy = (move.clientY - startY) * layout.height_mm / page.clientHeight;
    const rect = corner ? resizeImageRect(original,dx,dy,corner,pageRect) : fitImageRect([original[0]+dx,original[1]+dy,original[2],original[3]],pageRect);
    changed = rect.some((v,i) => Math.abs(v-original[i]) > 0.05);
    paint(rect); q.stem_image.rect = rect;
    scroll.scrollLeft = scrollX; scroll.scrollTop = scrollY;
  };
  const finish = move => { update(move); cleanup(); if (changed) markChanged("调整题图"); else if (!wasOpen) showActionCard(q.id,{x:move.clientX,y:move.clientY}); };
  const cancel = () => { q.stem_image.rect = savedRect; paint(original); cleanup(); };
  const cleanup = () => { element.classList.remove("dragging"); element.removeEventListener("pointermove",update); element.removeEventListener("pointerup",finish); element.removeEventListener("pointercancel",cancel); if(element.hasPointerCapture(event.pointerId)) element.releasePointerCapture(event.pointerId); cancelDrag = null; };
  cancelDrag = cancel;
  element.addEventListener("pointermove", update);
  element.addEventListener("pointerup", finish);
  element.addEventListener("pointercancel", cancel);
}

async function render() {
  if (!project) return;
  const serial = ++renderSerial; const snapshot = structuredClone(project);
  setStatus("正在更新预览…");
  try {
    const response = await api("/api/render", snapshot); const result = await response.json();
    if (serial !== renderSerial) return;
    acceptResult(result);
  } catch (error) { if (serial === renderSerial) {
    setStatus("预览未更新 · 编辑内容已保留，可点击重试");
    $("#retryPreview").hidden=false;
    notify(`预览更新失败，未回退您的修改：${error.message}`);
  } }
}

function acceptResult(result,{record=null,reset=false}={}) {
  $("#retryPreview").hidden=true;
  project = structuredClone(result.project); renderedRevision = project.revision;
  if(!selectedQuestion()?.fill_blanks?.some(b=>b.id===selectedBlankId))selectedBlankId=null;
  lastResult = result;
  // Automatic layout is applied once. Later edits use the resulting anchors.
  if(!project.subjective_questions.some(q=>q.slot_page!=null && q.slot_column!=null)) freezeSlots();
  settlePinnedStarts(project,allBlocks());
  if(reset)history.reset(project);
  else if(record)history.push(project,record);
  else history.normalize(project);
  dirty=history.dirty;publishDesktopState();
  if(dirty)drafts?.changed(project);
  drawPages(result); renderQuestionList(); renderSectionTotals();
  const summary = result.summary;
  setStatus(`${summary.page_count} 页 · ${summary.counts.objective_questions} 道客观题 · ${summary.counts.subjective_questions} 道主观题`);
  const total=summary.counts.total_score, target=project.target_total_score;
  const scoreState=Math.abs(total-target)<1e-6?"equal":total<target?"under":"over";
  const scoreHint=scoreState==="equal"?"总分已达标":scoreState==="under"?`还差 ${Number((target-total).toFixed(6))} 分`:`超出 ${Number((total-target).toFixed(6))} 分`;
  $("#scoreSummary").innerHTML=`总分 <span class="score-number score-${scoreState}" title="${scoreHint}">${total}</span> / 目标 <span class="score-number score-target">${target}</span>`;
  const issues = [...summary.errors,...summary.warnings.filter(issue=>issue.code!=="score_mismatch")], issueEl = $("#issues");
  issueEl.hidden = issues.length === 0; issueEl.classList.toggle("error", summary.errors.length > 0);
  issueEl.textContent = issues.map(i => i.message).join("；");
  $("#addPage").disabled=summary.page_count>=30 || project.blank_pages>=10;
  if(revealLastPage) { revealLastPage=false; $("#pages").lastElementChild?.scrollIntoView({block:"start",inline:"nearest"}); }
  if (pendingRevealId && pendingRevealId === selectedId) {
    const id = pendingRevealId; pendingRevealId = null;
    document.querySelector(`.hit-block[data-id="${CSS.escape(id)}"]`)?.scrollIntoView({block:"center", inline:"nearest"});
  } else if (menuState) {
    updateMenuButtons();
    if (!$("#questionEditor")?.contains(document.activeElement)) renderQuestionEditor();
    positionActionCard();
  }
}

async function replaceProject(data) {
  if(project)await drafts?.flush();
  data=structuredClone(data);
  if(!data.web_tiling) data.web_tiling={version:1};
  setBusy(true); clearTimeout(renderTimer); renderSerial++;
  try {
    const response = await api("/api/render", data);
    const result = await response.json();
    await drafts?.newDocument();
    projectEpoch++;webDocumentName='未命名答题卡';
    selectedId = null; selectionVisible = false; pendingRevealId = null; revealLastPage=false; dirty = false;
    acceptResult(result,{reset:true}); fillFields();
    if(window.__PAPER_DESKTOP__)await desktopCall('newDocument');
    $("#canvasScroll").scrollTo(0,0);
  } finally { setBusy(false); onboarding?.considerAutoStart(); }
}

function currentBlock() {
  if (!lastResult || !selectedId) return null;
  for (const page of lastResult.pages) { const block = page.layout.subjective_blocks.find(b => b.question_id === selectedId); if (block) return block; }
  return null;
}
function allBlocks() { const out = new Map(); for (const page of lastResult?.pages || []) for (const block of page.layout.subjective_blocks) out.set(block.question_id, block); return out; }
function freezeSlots() {
  freezeQuestionSlots(project,allBlocks());
}
function clearSlots(target) { for (const q of target.subjective_questions) { q.slot_page = null; q.slot_column = null; q.start_new_page = false; if(q.web_placement_base_height_mm!=null) q.height_mm=q.web_placement_base_height_mm; delete q.web_placement_base_height_mm; delete q.web_continuation; delete q.web_fixed_height; delete q.web_end_at_primary; delete q.web_start_gap_mm; delete q.web_no_auto_extend; } }
async function autoLayout() {
  if(!geometryReady()) return;
  const candidate=structuredClone(project);
  clearSlots(candidate); candidate.web_tiling={version:1,reset:true}; candidate.revision=(candidate.revision || 1)+1;
  clearTimeout(renderTimer); renderSerial++; setBusy(true);
  try {
    const result=await (await api("/api/render",candidate)).json();
    acceptResult(result,{record:"自动排版"});
    notify("已完成自动排版，可以继续手动调整。");
  } catch(error) { notify(error.message); }
  finally { setBusy(false); }
}
async function moveSlot(action,{whole=false,showMenu=true}={}) {
  if (!geometryReady()) return;
  const id=selectedId, original=lastResult, point=menuState?.point;
  const candidate=structuredClone(project);
  let started=false, moved=false;
  try {
    if (!moveQuestion(candidate,allBlocks(),id,action)) { notify("题目位置没有变化。"); return; }
    const moving=candidate.subjective_questions.find(q=>q.id===id);
    if(whole) delete moving.web_continuation;
    if(!candidate.web_tiling && action==="prev" && !whole && moving.height_mm>50) {
      const first=Math.max(minHeights[moving.kind],50);
      if(moving.height_mm>first+16) moving.web_continuation={primary_height_mm:first,
        continuation_height_mm:Math.max(16,moving.height_mm-first),pin_to_bottom:true};
    }
    started=true; clearTimeout(renderTimer); renderSerial++;
    candidate.revision=(candidate.revision || 1)+1;
    setBusy(true); setStatus("正在检查目标页的可用空间…");
    let result=await (await api("/api/render",candidate)).json();
    const requested=candidate.web_tiling ? {slot_page:candidate.web_tiling.starts[id].page,slot_column:candidate.web_tiling.starts[id].side} : candidate.subjective_questions.find(q => q.id===id);
    const actual=result.pages.flatMap(page => page.layout.subjective_blocks).find(block => block.question_id===id);
    const landed=actual?.page_index===requested.slot_page &&
      (["prev","next"].includes(action) || actual.column_id.endsWith(`-${requested.slot_column}`));
    if (!landed) throw new Error(`第 ${requested.slot_page} 页${["left","right"].includes(action) ? (requested.slot_column==="L"?"左栏":"右栏") : ""}剩余空间不足，已保留原位置。可减小本题或前题的题高，再尝试移动。`);
    const contentPages=result.summary.page_count-(candidate.blank_pages || 0);
    const remainingBlanks=Math.min(candidate.blank_pages || 0,Math.max(0,original.summary.page_count-contentPages));
    if(remainingBlanks!==candidate.blank_pages) {
      candidate.blank_pages=remainingBlanks;
      result=await (await api("/api/render",candidate)).json();
    }
    acceptResult(result,{record:"移动题目"}); moved=true;
    notify(whole?"上一题已移到上一栏。":
      action==="prev" && moving.web_continuation?"题目已从上一页末尾开始，续答区下沿可拖动调整。":"题目已移动。");
  } catch(error) {
    if (started) { const summary=original.summary; setStatus(`${summary.page_count} 页 · ${summary.counts.objective_questions} 道客观题 · ${summary.counts.subjective_questions} 道主观题`); }
    notify(error.message);
  } finally {
    if(started) {
      setBusy(false);
      if(moved) document.querySelector(`.hit-block[data-id="${CSS.escape(id)}"]`)?.scrollIntoView({block:"center",inline:"nearest"});
      if(showMenu && selectedId===id) showActionCard(id,moved?null:point);
    }
  }
}

async function moveFillGroup(action) {
  if (!geometryReady() || !project.web_tiling) return;
  const id=selectedId, original=lastResult, point=menuState?.point;
  const candidate=structuredClone(project);
  try {
    const movement=moveTiledFillGroup(candidate,id,action);
    candidate.revision=(candidate.revision || 1)+1;
    clearTimeout(renderTimer); renderSerial++; setBusy(true); setStatus("正在移动填空题组并重新排版…");
    const result=await (await api("/api/render",candidate)).json();
    const moving=result.pages.flatMap(page=>page.layout.subjective_blocks).find(block=>block.question_id===id);
    const requested=candidate.web_tiling.starts[id];
    if(!moving || moving.page_index!==requested.page || !moving.column_id.endsWith(`-${requested.side}`))
      throw new Error("目标页空间不足，填空题组未移动。");
    acceptResult(result,{record:"移动填空题组"});
    notify(action==="fill-prev-page"
      ? `已将第${displayNumbers()[movement.first]}题${movement.first===id?'':`至第${displayNumbers()[id]}题`}移到第${requested.page}页，后续填空题留在原页。`
      : `已将第${displayNumbers()[id]}题及其后续填空题移到第${requested.page}页。`);
  } catch(error) {
    if(original) setStatus(`${original.summary.page_count} 页 · ${original.summary.counts.objective_questions} 道客观题 · ${original.summary.counts.subjective_questions} 道主观题`);
    notify(error.message);
  } finally {
    setBusy(false);
    if(selectedId===id) showActionCard(id,point);
  }
}

async function performAction(action) {
  if (action === "close") { closeActionCard(); return; }
  const q = selectedQuestion();
  const confirmation=$(".delete-confirm");
  if (["fill-prev-page","fill-next-page"].includes(action)) { moveFillGroup(action); return; }
  if (action === "delete-cancel") {
    if(confirmation) confirmation.hidden=true;
    $(".delete-button")?.setAttribute("aria-expanded","false");
    $(".delete-button")?.focus(); return;
  }
  if(!["delete","delete-confirm"].includes(action) && confirmation) { confirmation.hidden=true; $(".delete-button")?.setAttribute("aria-expanded","false"); }
  if (["prev","next","left","right"].includes(action)) { moveSlot(action); return; }
  if (action === "image") { if (q && geometryReady()) { $("#imageFile").dataset.questionId=q.id; $("#imageFile").click(); } return; }
  if (action === "auto") { $('#autoLayoutConfirm').hidden=false;$('#confirmAutoLayout').focus();return; }
  if (!q) return;
  const index = project.subjective_questions.indexOf(q);
  if (action === "delete") {
    if(!confirmation) return;
    confirmation.dataset.mode="question";
    confirmation.dataset.id=q.id;
    confirmation.querySelector("p").textContent=`确定删除 ${displayNumbers()[q.id]} · ${kinds[q.kind]}？`;
    confirmation.hidden=false; $(".delete-button").setAttribute("aria-expanded","true");
    confirmation.querySelector('[data-action="delete-cancel"]').focus();
    return;
  }
  if (action === "delete-confirm") {
    if(!confirmation || confirmation.hidden || confirmation.dataset.id!==q.id) return;
    if(confirmation.dataset.mode==='blank') {
      const bid=confirmation.dataset.blank;
      commitFillEdit(candidate=>removeBlank(candidate.subjective_questions.find(item=>item.id===q.id),bid),'已删除此空，剩余空已重新均分总分。');return;
    }
    if(project.web_tiling) removeTiledQuestion(project,q.id);
    else project.subjective_questions.splice(index,1);
    selectedId = null; selectionVisible = false; pendingRevealId = null;
    closeActionCard(); renderQuestionList(); drawSelection(); markChanged("删除题目");
    notify("本题已删除。");
    return;
  }
  if(q.kind==='fill' && ['fill-up','fill-down','blank-add','blank-break','blank-delete'].includes(action)) {
    if(!geometryReady())return;
    if(action==='blank-delete') {
      if(!selectedBlankId || ensureBlanks(q).length<=1)return;
      confirmation.dataset.mode='blank';confirmation.dataset.id=q.id;confirmation.dataset.blank=selectedBlankId;
      confirmation.querySelector('p').textContent=`确定删除第${q.fill_blanks.findIndex(b=>b.id===selectedBlankId)+1}空？本题总分不变，剩余空将重新均分。`;
      confirmation.hidden=false;confirmation.querySelector('[data-action="delete-cancel"]').focus();return;
    }
    const bid=selectedBlankId;
    commitFillEdit(candidate=>{
      const target=candidate.subjective_questions.find(item=>item.id===q.id);
      if(action==='blank-add')addBlank(target,newQuestionId());
      else if(action==='blank-break')toggleBlankBreak(target,bid,currentBlock().question_rect.w);
      else swapQuestion(candidate,allBlocks(),q.id,action==='fill-up'?-1:1);
    },action==='blank-add'?'已新增一空，各空已重新均分本题总分。':'已更新填空题。');return;
  }
  if (action === "remove-image") {
    if (!q.stem_image?.data || !await askEditorConfirm("仅删除本题的题图？题目、分值和提示都会保留。",{title:'删除题图',accept:'删除题图'})) return;
    q.stem_image = null;
    renderQuestionEditor(); positionActionCard(); markChanged("删除题图");
    notify("题图已删除，题目、分值和提示已保留。");
    return;
  }

}

async function exportPdf(allowWarnings = false, snapshot = structuredClone(project)) {
  exportingPdf=true;$("#exportPdf").disabled = true;publishDesktopState();
  setStatus("正在生成 PDF…");
  const name = fileName(".pdf");
  try { const response = await api("/api/pdf",snapshot,{"X-Allow-Warnings":allowWarnings ? "1" : "0"}); const blob = await response.blob(); download(blob,name); if(!window.__PAPER_DESKTOP__)notify("PDF 已下载。"); }
  catch (error) {
    const visibleIssues=(error.issues || []).filter(issue=>issue.code!=="score_mismatch");
    if(error.status===409 && !allowWarnings && (!visibleIssues.length || await askEditorConfirm(`${visibleIssues.map(i=>i.message).join("\n")}\n\n继续导出 PDF？`,{title:'确认导出',accept:'继续导出'}))) return await exportPdf(true,snapshot);
    notify([error.message,...visibleIssues.map(i=>i.message)].join("；"));
  }
  finally { exportingPdf=false;$("#exportPdf").disabled = false; publishDesktopState();scheduleRender(0); }
}

async function browserCommand(command){
  if(command==='tour'){if(!onboarding.start())notify('请等待预览加载后再打开新手引导。');return;}
  if(command==='about'){
    $('#webAboutVersion').textContent='网页版';$('#webAboutDialog').showModal();publishDesktopState();
    try{const response=await fetch(apiUrl('/version.json'));if(response.ok){const info=await response.json();$('#webAboutVersion').textContent='版本 '+info.version;}}catch{}
    return;
  }
  if(!desktopCommand(command))notify('请等待当前操作完成后重试。');
}

function bindEvents() {
  if(!window.__PAPER_DESKTOP__){webToolbar=new BrowserToolbar($('#webToolbar'),browserCommand);$('#webAboutDialog').addEventListener('close',publishDesktopState);}

  // Desktop mode is already installed and blocks external navigation.
  $("#downloadApp").hidden = !!window.__PAPER_DESKTOP__;
  $("#downloadApp").addEventListener("click",()=>$("#clientDownloadDialog").showModal());
  bindSidebarResize();
  bindQuestionSorting();
  bindZoomDock();
  const questionList = $("#questionList");
  questionList.addEventListener("focusin", event => {
    if (event.target.matches("[data-question-score],[data-blank-score]")) event.target.closest(".question-row").draggable = false;
  });
  questionList.addEventListener("focusout", event => {
    const input = event.target;
    if (!input.matches("[data-question-score],[data-blank-score]")) return;
    input.closest(".question-row").draggable = true;
    // Programmatic edits may not emit a native change on blur. Commit them
    // explicitly, except during a list rebuild.
    if (!rebuildingQuestionList) input.dispatchEvent(new Event("change", {bubbles:true}));
    // A preview may have been deferred while the number input had focus.
    // Wait until blur completes, so committing the value cannot lose focus.
    if (deferredQuestionListRender) queueMicrotask(() => {
      if (deferredQuestionListRender) renderQuestionList();
    });
  });
  questionList.addEventListener("keydown", event => {
    const input = event.target;
    if (!input.matches("[data-question-score],[data-blank-score]")) return;
    if (event.key === "Enter" || event.key === "Escape") {
      event.preventDefault(); event.stopPropagation();
      if (event.key === "Escape") {
        const q=project.subjective_questions.find(q=>q.id===(input.dataset.questionScore || input.dataset.blankQuestion));
        input.value=input.dataset.blankScore?q?.fill_blanks.find(b=>b.id===input.dataset.blankScore)?.score ?? '':q?.score ?? '';
      }
      else input.dispatchEvent(new Event("change", {bubbles:true}));
      input.blur();
    }
  });
  document.querySelectorAll("[data-icon]").forEach(el => { el.innerHTML = icon(el.dataset.icon); });
  document.addEventListener("click", async event => {
    if(onboarding?.active)return;
    const panelToggle=event.target.closest("[data-collapse-panel]");
    if(panelToggle) {
      const id=panelToggle.dataset.collapsePanel, collapsed=collapsedPanels.has(id);
      if(collapsed) collapsedPanels.delete(id); else collapsedPanels.add(id);
      const panel=document.getElementById(id); panel.classList.toggle("collapsed",!collapsed);
      panelToggle.setAttribute("aria-expanded",String(collapsed)); panelToggle.title=`${collapsed?'折叠':'展开'}${id==='objectivePanel'?'客观题':'主观题'}`;
      return;
    }
    const groupToggle=event.target.closest("[data-collapse-group]");
    if(groupToggle) {
      const id=groupToggle.dataset.collapseGroup, collapsed=collapsedQuestionGroups.has(id);
      if(collapsed) collapsedQuestionGroups.delete(id); else collapsedQuestionGroups.add(id);
      renderQuestionList();
      return;
    }
    if (event.target.closest("#questionList") && Date.now() < suppressListClickUntil) return;
    const blankButton=event.target.closest('[data-select-blank]');
    if(blankButton) {selectBlank(blankButton.dataset.blankQuestion,blankButton.dataset.selectBlank);return;}
    if (event.target.closest(".chip-score,[data-question-score],[data-blank-score],[data-major-start],.add-row")) return;
    const removeType = event.target.closest("[data-remove-objective]");
    if (removeType) {
      const kind = removeType.dataset.removeObjective;
      if (await askEditorConfirm(`删除${objectiveNames[kind]}及其中的 ${section(kind).question_ids.length} 道题？`,{title:'删除题型',accept:'删除题型'})) {
        section(kind).question_ids = []; renderObjectiveFields(); renderQuestionList(); markChanged();
      }
      return;
    }
    const action = event.target.closest("[data-action]");
    if (action) { event.stopPropagation(); performAction(action.dataset.action); return; }
    const row = event.target.closest("[data-select]");
    if (row) {
      const id = row.dataset.select;
      document.querySelector(`.hit-block[data-id="${CSS.escape(id)}"]`)?.scrollIntoView({block:"center", inline:"nearest"});
      selectQuestion(id);
      return;
    }
    if (!event.target.closest(".action-card,.hit-block,.image-hit,.boundary-hit,.blank-hit")) { closeActionCard(); selectionVisible = false; renderQuestionList(); drawSelection(); }
  });
  document.addEventListener("focusin",()=>{inputSession++;history.breakGroup();});
  document.addEventListener("input", event => { const el = event.target; if (el.matches("[data-field],[data-nested]") && el.type === "text") { if (el.dataset.field) project[el.dataset.field] = el.value; else { const [parent,key] = el.dataset.nested.split("."); project[parent][key] = el.value; } markChanged("修改基本信息",`field:${el.dataset.field||el.dataset.nested}:${inputSession}`); } if (el.matches("[data-qfield=hint]")) { const q=selectedQuestion(); if(q) { q.hint=el.value; markChanged("修改题目提示",`hint:${q.id}:${inputSession}`); } } });
  document.addEventListener("change", event => {
    const el = event.target;
    if(el.matches('[data-popup-blank-score]')) {
      const q=selectedQuestion(),blank=q?.fill_blanks?.find(b=>b.id===selectedBlankId);
      if(!blank || q.fill_blanks.length<2)return;
      try {setBlankScore(q,blank.id,normalizeQuestionScore(el.value));el.value=blank.score;renderQuestionList();renderQuestionEditor();markChanged('修改填空分值');}
      catch(error){el.value=blank.score;notify(error.message);}return;
    }
    if(el.matches('[data-blank-score]')) {
      const q=project.subjective_questions.find(q=>q.id===el.dataset.blankQuestion);if(!q)return;
      try {setBlankScore(q,el.dataset.blankScore,normalizeQuestionScore(el.value));el.value=q.fill_blanks.find(b=>b.id===el.dataset.blankScore).score;renderQuestionList();renderQuestionEditor();markChanged();}
      catch(error){el.value=q.fill_blanks.find(b=>b.id===el.dataset.blankScore)?.score;notify(error.message);}return;
    }
    if (el.matches("[data-question-score]")) {
      const q = project.subjective_questions.find(q => q.id === el.dataset.questionScore);
      if (!q) return;
      try {
        const score = normalizeQuestionScore(el.value);
        el.value = score;
        if (score === q.score) return;
        if(q.kind==='fill')setFillTotal(q,score);else q.score = score;
        const row = el.closest(".question-row"), label = `${displayNumbers()[q.id]}·${kinds[q.kind].replace(/题$/, "")}·${score}分`;
        row.setAttribute("aria-label", label); row.title = `${label}；拖动排序`;
        row.querySelector(".question-select").setAttribute("aria-label", `选中${label}`);
        if (menuState?.id === q.id) {
          const popupScore = $(".action-card [data-qfield=score]");
          if (popupScore) popupScore.value = score;
        }
        if(q.kind==='fill'){renderQuestionList();renderQuestionEditor();}
        markChanged();
      } catch (error) { el.value = q.score; notify(error.message); }
      return;
    }

    if (el.matches("[data-field],[data-nested]")) { let value = el.type === "checkbox" ? el.checked : el.type === "number" ? Number(el.value) : el.value; if (el.type === "number") value = Math.max(Number(el.min || 0),Math.min(Number(el.max || 9999),value)); if (el.dataset.field) project[el.dataset.field] = value; else { const [parent,key] = el.dataset.nested.split("."); project[parent][key] = value; } markChanged(); }
    if (el.matches("[data-objective]")) { const s=section(el.dataset.objective); if (el.dataset.property === "score") s.score_per_question = Math.max(0,Math.min(1000,Number(el.value))); else if(el.dataset.property === "options") { const count=Math.max(2,Math.min(8,Math.trunc(Number(el.value)))); s.option_labels=Array.from({length:count},(_,i)=>s.option_labels[i] || String.fromCharCode(65+i)); el.value=count; } else { const count=Math.max(1,Math.min(500,Math.trunc(Number(el.value)))); while(s.question_ids.length<count) s.question_ids.push(newQuestionId()); s.question_ids.length=count; el.value=count; } renderQuestionList(); markChanged(); }
    if (el.matches("[data-qfield]")) {
      const q=selectedQuestion(); if (!q) return;
      const field=el.dataset.qfield;
      if(field==="hint") q.hint=el.value;
      else if(field==="score") {
        if(q.kind==='fill') {try {setFillTotal(q,normalizeQuestionScore(el.value));} catch(error){el.value=q.score;notify(error.message);return;}}
        else q.score=Math.max(0,Math.min(1000,Number(el.value) || 0));
        el.value=q.score;
      } else return;
      renderQuestionList(); renderQuestionEditor(); markChanged();
    }
    if (el.matches("[data-image-width]")) { const q=selectedQuestion(), block=currentBlock(); if(!q?.stem_image?.data || !block || !geometryReady()) return; const sr=block.stem_image_rect, br=block.question_rect; const width=Math.max(2,Math.min(br.w-4,Number(el.value))); q.stem_image.rect=fitImageRect([sr.x-br.x,sr.y-br.y,width,width*sr.h/sr.w],br); el.value=q.stem_image.rect[2].toFixed(1); markChanged(); }
  });
  $("#addObjectiveKind").addEventListener("change", event => {
    const kind=event.target.value; if(!kind || section(kind).question_ids.length) return;
    const remaining=500-project.objective_sections.reduce((sum,s)=>sum+s.question_ids.length,0);
    if(remaining<=0) { notify("客观题最多支持 500 道。"); event.target.value=""; return; }
    section(kind).question_ids=Array.from({length:Math.min(10,remaining)},()=>newQuestionId());
    renderObjectiveFields(); renderQuestionList(); markChanged();
  });
  document.querySelectorAll("[data-insert-position]").forEach(button=>button.addEventListener("click",()=>{
    const switcher=button.closest(".position-switch");
    switcher.dataset.position=button.dataset.insertPosition;
    switcher.querySelectorAll("button").forEach(item=>item.setAttribute("aria-pressed",String(item===button)));
  }));
  $("#newQuestionKind").addEventListener("change", () => { $("#addQuestion").disabled=!$("#newQuestionKind").value; });
  $("#addQuestion").addEventListener("click", () => {
    const kind=$("#newQuestionKind").value; if(!kind) return;
    if(project.subjective_questions.length>=200) return notify("主观题最多支持 200 道。");
    const [score,height]=defaults[kind];
    const q={id:newQuestionId(),kind,score,height_mm:height,hint:"",start_new_page:false,slot_page:null,slot_column:null,stem_image:null};
    const previousProject=structuredClone(project);
    try {insertQuestion(project,selectedId,q,$(".position-switch").dataset.position==="before"?selectedId:null);}
    catch(error) {project=previousProject;notify(error.message);return;}
    closeActionCard(); selectedId=q.id; selectionVisible = true; pendingRevealId=q.id; renderQuestionList(); markChanged("添加题目");
  });
  $("#addPage").addEventListener("click",()=>{
    if(!geometryReady()) return;
    if(lastResult.summary.page_count>=30 || project.blank_pages>=10) return;
    if(project.web_tiling) {
      try {addTiledPage(project);} catch(error) {notify(error.message); return;}
    } else project.blank_pages=(project.blank_pages || 0)+1;
    selectedId=null; selectionVisible=false; pendingRevealId=null;
    revealLastPage=true; closeActionCard(); markChanged("新增一页");
  });
  $("#autoLayout").addEventListener("click",() => performAction("auto"));
  $('#cancelAutoLayout').addEventListener('click',()=>{$('#autoLayoutConfirm').hidden=true;$('#autoLayout').focus();});
  $('#confirmAutoLayout').addEventListener('click',()=>{$('#autoLayoutConfirm').hidden=true;autoLayout();});
  $("#saveProject").addEventListener("click",() => saveProjectFile());
  $("#exportPdf").addEventListener("click",() => exportPdf());
  $("#openProject").addEventListener("click",() => window.__PAPER_DESKTOP__ ? openNativeProject() : $("#projectFile").click());
  $("#projectFile").addEventListener("change",async event => {
    const file=event.target.files[0]; event.target.value="";
    if(!file || (dirty && !await askEditorConfirm("当前项目尚未下载保存，确定打开其他项目？",{title:'打开其他项目',accept:'不保存并打开'}))) return;
    if(file.size>16*1024*1024) return notify("项目文件不能超过 16 MB。");
    try { await replaceProject(JSON.parse((await file.text()).replace(/^\uFEFF/,""))); webDocumentName=file.name;publishDesktopState();notify("项目已打开。"); }
    catch(error) { notify(`打开失败：${error.message}`); }
  });
  $("#newProject").addEventListener("click",async () => {
    document.activeElement?.blur();
    if(dirty && !await askEditorConfirm(window.__PAPER_DESKTOP__?
      '当前项目尚未手动保存。新建前会保存本机恢复草稿，但建议先手动保存项目文件。确定继续？':
      '当前项目尚未下载保存，确定新建？',{title:'新建答题卡',accept:'不保存项目并新建'})) return;
    setBusy(true);
    try { const response=await fetch(apiUrl("/api/default")); await replaceProject((await response.json()).project); }
    catch(error) { notify(error.message); }
    finally { setBusy(false); }
  });
  $("#imageFile").addEventListener("change",uploadImage);
  $("#zoomOut").addEventListener("click",() => setZoom(zoom-25)); $("#zoomIn").addEventListener("click",() => setZoom(zoom+25));
  $("#canvasScroll").addEventListener("wheel",event => { if(cancelDrag) { event.preventDefault(); return; } if(event.ctrlKey) { event.preventDefault(); setZoom(zoom + (event.deltaY < 0 ? 10 : -10)); } },{passive:false});
  let resizeFrame = 0;
  new ResizeObserver(() => {
    cancelAnimationFrame(resizeFrame);
    resizeFrame = requestAnimationFrame(() => { sizePages(); positionActionCard(); positionZoomControls(); });
  }).observe($("#canvasScroll"));
  window.addEventListener("beforeunload",event => { if(dirty) { event.preventDefault(); event.returnValue=""; } });
  window.addEventListener("keydown", event => {
    if(onboarding?.active || event.isComposing)return;
    if(event.key==="Escape"){cancelDrag?.();cancelSidebarDrag?.();cancelZoomDrag?.();closeActionCard();$('#autoLayoutConfirm').hidden=true;}
    if(!(event.ctrlKey||event.metaKey)||!project)return;
    const key=event.key.toLowerCase();
    if(['s','z','y'].includes(key)){event.preventDefault();
      if(key==='s')saveProjectFile(event.shiftKey);
      else restoreHistory(key==='y'||event.shiftKey?'redo':'undo');
    }
  });
}

async function uploadImage(event) {
  const file = event.target.files[0], id = event.target.dataset.questionId;
  event.target.value = "";
  if (!file || !geometryReady()) return;
  const q = project.subjective_questions.find(q => q.id === id), block = allBlocks().get(id);
  if (!q || !block) return;
  if (!["image/png","image/jpeg","image/webp"].includes(file.type)) return notify("请选择 PNG、JPEG 或 WebP 图片。");
  if(window.__PAPER_DESKTOP__){
    if(file.size>128*1024*1024)return notify('App 单张题图超过 128 MB 安全上限，请裁剪后重试。');
    setBusy(true);clearTimeout(renderTimer);renderSerial++;
    setStatus('正在导入题图，保留原图并生成预览…');
    try{
      const response=await fetch(apiUrl('/api/local/images'),{method:'POST',headers:{'Content-Type':'application/octet-stream','X-Image-References':JSON.stringify(project.subjective_questions.filter(item=>item.id!==id && item.stem_image?.data?.startsWith('local-image:')).map(item=>item.stem_image.data))},body:file});
      const info=await response.json();if(!response.ok)throw new Error(info.error || '图片导入失败');
      q.stem_image={data:info.data,mime:info.mime,rect:initialImageRect(info.width,info.height,block.question_rect)};
      selectedId=id;renderQuestionEditor();markChanged('上传题图');notify('图片已添加。预览使用缩略图，PDF 导出使用原图。');
    }catch(error){notify(`图片读取失败：${error.message}`);}
    finally{setBusy(false);scheduleRender(0);}
    return;
  }
  if (file.size > 10*1024*1024) return notify("单张图片不能超过 10 MB。");
  const image = new Image(), url = URL.createObjectURL(file);
  setBusy(true); clearTimeout(renderTimer); renderSerial++;
  try {
    await new Promise((resolve,reject) => { image.onload=resolve; image.onerror=() => reject(new Error("无法解码图片")); image.src=url; });
    if(image.naturalWidth*image.naturalHeight>16_000_000) throw new Error("图片不能超过 1600 万像素。");
    // Flatten EXIF orientation so browser and PDF use identical image pixels.
    const canvas=document.createElement("canvas"); canvas.width=image.naturalWidth; canvas.height=image.naturalHeight;
    canvas.getContext("2d").drawImage(image,0,0);
    const blob=await new Promise(resolve => canvas.toBlob(resolve,file.type,0.95));
    if(!blob || blob.size>10*1024*1024) throw new Error("处理后图片超过 10 MB，请压缩图片后再上传。");
    const binary=new Uint8Array(await blob.arrayBuffer()); let text="";
    for(let i=0;i<binary.length;i+=32768) text+=String.fromCharCode(...binary.subarray(i,i+32768));
    q.stem_image={data:btoa(text),mime:blob.type,rect:initialImageRect(image.naturalWidth,image.naturalHeight,block.question_rect)};
    selectedId=id; renderQuestionEditor(); markChanged("上传题图"); notify("图片已添加，可拖动图片或四角控制点。");
  } catch(error) { notify(`图片读取失败：${error.message}`); }
  finally { URL.revokeObjectURL(url); setBusy(false); }
}

function setZoom(value) {
  if(cancelDrag) return;
  closeActionCard(); zoom=Math.max(25,Math.min(400,value)); sizePages(); positionZoomControls();
  $("#zoomIn").disabled=zoom>=400; $("#zoomOut").disabled=zoom<=25;
  $("#zoomIn").title=`放大答题卡（当前为适合宽度的 ${zoom}%）`;
  $("#zoomOut").title=`缩小答题卡（当前为适合宽度的 ${zoom}%）`;
}

function draftStatus(state, detail) {
  const el=$("#draftStatus");el.dataset.state=state;
  el.textContent=state==="saved"?`本机草稿已保存 ${new Date(detail).toLocaleTimeString()}`:
    state==="error"?"草稿保存失败，请手动保存项目":"正在保存本机草稿…";
  el.title=state==="error"?String(detail):"仅保存在这台电脑；不替代手动保存的项目文件";
}
async function saveLocalDraft(){
  if(!drafts || !project || draftPending)return;
  document.activeElement?.blur();draftPending=true;publishDesktopState();
  try {drafts.changed(project);await drafts.flush();notify('本机草稿已保存；正式备份请使用“保存”生成项目文件。');}
  catch(error){notify(`草稿保存失败：${error.message}`);}
  finally {draftPending=false;publishDesktopState();}
}
async function showRecovery() {
  if(!window.__PAPER_DESKTOP__ || !draftStore || draftPending || $('#recoveryDialog').open)return;
  draftPending=true;publishDesktopState();
  const list=$("#draftList");list.replaceChildren();
  try {
    const records=await draftStore.list();
    for(const record of records) {
      const button=document.createElement("button");button.className="secondary";
      button.textContent=`${record.title} · ${new Date(record.updated).toLocaleString()}`;
      button.onclick=async()=>{
        try {
          if(project)await drafts.flush();
          const saved=await draftStore.read(record.id);
          if(!saved?.project || saved.format!==1)throw new Error("草稿不可用或来自不兼容的新版本");
          try {await replaceProject(saved.project);history.saved=null;dirty=true;publishDesktopState();}
          catch(error) {
            // Even a network outage must not prevent access to the saved editing state.
            await drafts.newDocument();project=structuredClone(saved.project);projectEpoch++;
            lastResult=null;renderedRevision=null;selectedId=null;selectionVisible=false;
            history.reset(project,{saved:false});if(window.__PAPER_DESKTOP__)await desktopCall('newDocument');publishDesktopState();
            $("#pages").replaceChildren();fillFields();setBusy(false);
            setStatus("草稿已恢复，预览暂不可用");$("#retryPreview").hidden=false;
          }
          dirty=true;drafts.changed(project);await drafts.flush();
          $("#recoveryDialog").close();notify("已恢复本机草稿。原草稿仍保留。");
        }catch(error){notify(`恢复失败：${error.message}`);}
      };list.append(button);
    }
    if(!records.length)list.textContent="暂无本机草稿。";
    $("#recoveryDialog").showModal();
  } catch(error) {draftStatus("error",error);notify("无法读取草稿，请检查浏览器存储权限或本机磁盘。");}
  finally {draftPending=false;publishDesktopState();}
}
async function init() {
  bindEvents();
  $("#retryPreview").onclick=()=>render();
  $("#applyWebUpdate").onclick=async()=>{
    if(window.__PAPER_DESKTOP__ || editorState().busy || onboarding.active)return;
    document.activeElement?.blur();
    if(!await askEditorConfirm("网页不保存草稿。请确认已通过“保存项目”下载需要保留的答题卡，并检查文件已保存。刷新后将重新打开空白答题卡，当前编辑内容不会恢复。是否继续刷新？"))return;
    dirty=false;location.reload();
  };
  watchWebUpdates(()=>{$("#applyWebUpdate").hidden=false;});
  if(window.__PAPER_DESKTOP__){
    $("#recoverDraft").onclick=showRecovery;
    $("#closeRecovery").onclick=()=>$("#recoveryDialog").close();
    $("#retryDraft").onclick=saveLocalDraft;
    $("#recoveryDialog").addEventListener("close",publishDesktopState);
    try {
      draftStore=nativeStore();drafts=new DraftWriter(draftStore,draftStatus);
      const records=await draftStore.list();
      if(records.length)$("#draftStatus").textContent=`发现 ${records.length} 份本机草稿，可从文件菜单恢复`;
    } catch(error) {draftStatus("error",error);}
    document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="hidden")drafts?.flush().catch(()=>{});});
  }
  try {
    const response=await fetch(apiUrl("/api/default"));await replaceProject((await response.json()).project);
  }
  catch(error) {setStatus(window.__PAPER_DESKTOP__?"无法连接排版服务，可尝试恢复本机草稿":"无法连接排版服务，请检查网络后刷新页面");notify(error.message);}
  publishDesktopState();
  window.addEventListener("online",()=>{if(project)render();});
}
init();

// Desktop save status is acknowledged only after the native download completes.
// Cancelling a Save dialog must never clear the unsaved-changes guard.
if(window.__PAPER_DESKTOP__)window.paperDesktop=Object.freeze({
  startOnboarding:()=>onboarding?.start() || false,
  flushDraft:()=>{clearTimeout(renderTimer);renderSerial++;return drafts ? drafts.flush() : Promise.reject(new Error("草稿服务不可用"));},
  state:editorState,
  command:desktopCommand,
  downloadFinished:(url,success)=>{
    const saved=desktopDownloads.get(url);if(!saved)return;
    desktopDownloads.delete(url);publishDesktopState();
    if(success && saved.projectSave && saved.epoch===projectEpoch && saved.revision===project?.revision)dirty=false;
    notify(success?(saved.projectSave?'项目已保存。':'PDF 已保存。'):'已取消保存或保存未完成，当前设计仍保留在应用中。');
  },
});
