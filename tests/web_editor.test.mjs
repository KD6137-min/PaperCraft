import test from "node:test";
import assert from "node:assert/strict";
import {normalizeQuestionScore, sectionScoreTotals, boundaryResize, applyBoundaryResize, applyContinuationResize, freezeQuestionSlots, settlePinnedStarts, newQuestionId, orderedQuestions, displayNumbers, questionGroups, insertQuestion, reorderQuestions, moveQuestion, adjacentQuestion, swapQuestion, previewSize, initialImageRect, fitImageRect, resizeImageRect} from "../web/static/editor-core.js";

const questions = () => ({subjective_questions:[1,2,3,4].map(n => ({id:`q${n}`,kind:"calculation"}))});
const blocks = () => new Map([1,2,3,4].map(n => [`q${n}`,{page_index:n===4?2:1,column_id:n===4?"p2-L":"p1-R"}]));

test("next page starts in the left column and following questions retain order", () => {
  const p = questions();
  assert.equal(moveQuestion(p,blocks(),"q2","next"),true);
  assert.deepEqual(p.subjective_questions.map(q => [q.slot_page,q.slot_column]),[[1,"R"],[2,"L"],[2,"L"],[2,"L"]]);
});
test("moving backwards cannot cross an earlier question", () => {
  const p=questions(), snapshot=structuredClone(p);
  assert.throws(() => moveQuestion(p,blocks(),"q2","left"),/前一道题/);
  assert.deepEqual(p,snapshot);
});
test("mixed insertion order preserves consecutive major sections", () => {
  const p={subjective_questions:[{id:"a",kind:"fill"},{id:"b",kind:"short"},{id:"c",kind:"fill"}]};
  assert.deepEqual(orderedQuestions(p).map(q => q.id),["a","b","c"]);
  p.objective_sections=[{question_ids:["o"]}];
  assert.deepEqual(displayNumbers(p),{a:"二.1",b:"三.1",c:"四.1"});
  p.subjective_questions.splice(1,1);
  assert.deepEqual(displayNumbers(p),{a:"二.1",c:"二.2"});
});
test("exchange carries question content and exchanges page/column anchors", () => {
  const p=questions(), locations=blocks();
  p.subjective_questions[3].stem_image={data:"image-for-four",rect:[10,10,40,20]};
  p.subjective_questions[3].score=25;
  assert.equal(swapQuestion(p,locations,"q4",-1),true);
  assert.deepEqual(p.subjective_questions.map(q=>q.id),["q1","q2","q4","q3"]);
  assert.deepEqual(p.subjective_questions.map(q=>[q.slot_page,q.slot_column]),[[1,"R"],[1,"R"],[1,"R"],[2,"L"]]);
  assert.equal(p.subjective_questions[2].score,25);
  assert.equal(p.subjective_questions[2].stem_image.data,"image-for-four");
  const moved=new Map(p.subjective_questions.map(q=>[q.id,{page_index:q.slot_page,column_id:`p${q.slot_page}-${q.slot_column}`} ]));
  assert.equal(swapQuestion(p,moved,"q4",1),true);
  assert.deepEqual(p.subjective_questions.map(q=>q.id),["q1","q2","q3","q4"]);
});
test("exchange respects section boundaries and missing preview is non-destructive", () => {
  const p=questions(); p.subjective_questions[0].kind="fill";
  assert.equal(adjacentQuestion(p,"q2",-1),null);
  assert.equal(swapQuestion(p,blocks(),"q2",-1),false);
  assert.equal(swapQuestion(p,blocks(),"q4",1),false);
  const snapshot=structuredClone(p);
  assert.throws(()=>swapQuestion(p,new Map(),"q3",-1),/预览/);
  assert.deepEqual(p,snapshot);
});
test("preview fills available width and preserves paper ratio on zoom and resize", () => {
  const fit=previewSize(1100,364,257);
  assert.equal(fit.width,1100);
  assert.equal(fit.height,1100*257/364);
  assert.equal(previewSize(1100,364,257,125).width,1375);
  assert.equal(previewSize(800,364,257).width,800);
});
test("question ids do not require the HTTPS-only randomUUID API", () => {
  const original=crypto.randomUUID;
  crypto.randomUUID=undefined;
  try { const ids=Array.from({length:100},newQuestionId); assert.equal(new Set(ids).size,100); assert.match(ids[0],/^q-[0-9a-f]{24}$/); }
  finally { crypto.randomUUID=original; }
});
test("portrait images fit short questions without changing aspect ratio", () => {
  const r=initialImageRect(300,900,{w:140,h:14});
  assert.ok(r[0]>=2 && r[1]>=2 && r[1]+r[3]<=12);
  assert.ok(Math.abs(r[3]/r[2]-3)<1e-9);
});
test("moving images updates both axes and clamps to question bounds", () => {
  assert.deepEqual(fitImageRect([25,30,40,20],{w:140,h:70}),[25,30,40,20]);
  assert.deepEqual(fitImageRect([-20,100,40,20],{w:140,h:70}),[2,48,40,20]);
});
test("all four corner handles preserve aspect ratio and the opposite corner", () => {
  const original=[30,30,40,20], block={w:140,h:100};
  for(const corner of ["nw","ne","sw","se"]) {
    const r=resizeImageRect(original,corner.includes("w")?-5:5,corner.includes("n")?-5:5,corner,block);
    assert.ok(r[2]>40);
    assert.equal(r[2]/r[3],2);
    assert.equal(corner.includes("w")?r[0]+r[2]:r[0],corner.includes("w")?70:30);
    assert.equal(corner.includes("n")?r[1]+r[3]:r[1],corner.includes("n")?50:30);
  }
});

test("inserting after the selection keeps order and manual anchor", () => {
  const p={subjective_questions:[{id:"a",kind:"fill",slot_page:2,slot_column:"L"},{id:"b",kind:"fill"}],objective_sections:[{question_ids:["o"]}]};
  insertQuestion(p,"a",{id:"c",kind:"short"});
  assert.deepEqual(p.subjective_questions.map(q=>q.id),["a","c","b"]);
  assert.deepEqual([p.subjective_questions[1].slot_page,p.subjective_questions[1].slot_column],[2,"L"]);
  assert.deepEqual(displayNumbers(p),{a:"二.1",c:"三.1",b:"四.1"});
});


test("previous page follows a preceding question in the right column", () => {
  const p=questions(); p.subjective_questions[3].kind="short";
  assert.equal(moveQuestion(p,blocks(),"q4","prev"),true);
  assert.deepEqual([p.subjective_questions[3].slot_page,p.subjective_questions[3].slot_column],[1,"R"]);
});

test("previous page cannot jump ahead of a preceding question on the current page", () => {
  const p=questions(), locations=blocks(), snapshot=structuredClone(p);
  locations.set("q3",{page_index:2,column_id:"p2-L"});
  assert.throws(()=>moveQuestion(p,locations,"q4","prev"),/前一道题仍在第 2 页/);
  assert.deepEqual(p,snapshot);
});

test("dragging across groups keeps contents and assigns position anchors", () => {
  const p=questions(); p.objective_sections=[];
  p.subjective_questions[0].kind="fill";
  p.subjective_questions[3].stem_image={data:"four-image"};
  assert.equal(reorderQuestions(p,blocks(),["q4"],"q1",false),true);
  assert.deepEqual(p.subjective_questions.map(q=>q.id),["q4","q1","q2","q3"]);
  assert.deepEqual(p.subjective_questions.map(q=>[q.slot_page,q.slot_column]),[[1,"R"],[1,"R"],[1,"R"],[2,"L"]]);
  assert.equal(p.subjective_questions[0].stem_image.data,"four-image");
  assert.deepEqual(questionGroups(p).map(g=>g.questions.map(q=>q.id)),[["q4"],["q1"],["q2","q3"]]);
  assert.deepEqual(displayNumbers(p),{q4:"一.1",q1:"二.1",q2:"三.1",q3:"三.2"});
});

test("dragging a whole major preserves its internal order", () => {
  const p=questions();
  assert.equal(reorderQuestions(p,blocks(),["q1","q2"],"q4",true),true);
  assert.deepEqual(p.subjective_questions.map(q=>q.id),["q3","q4","q1","q2"]);
  const snapshot=structuredClone(p);
  assert.equal(reorderQuestions(p,blocks(),["q1","q2"],"q2",false),false);
  assert.deepEqual(p,snapshot);
  assert.throws(()=>reorderQuestions(p,new Map(),["q1"],"q3",false),/预览/);
  assert.deepEqual(p,snapshot);
});

test("major badge insertion becomes the first question and retains its anchor", () => {
  const p={objective_sections:[],subjective_questions:[{id:"a",kind:"fill",slot_page:2,slot_column:"L"},{id:"b",kind:"fill"}]};
  insertQuestion(p,null,{id:"new",kind:"fill"},"a");
  assert.deepEqual(p.subjective_questions.map(q=>q.id),["new","a","b"]);
  assert.deepEqual(displayNumbers(p),{new:"一.1",a:"一.2",b:"一.3"});
  assert.deepEqual([p.subjective_questions[0].slot_page,p.subjective_questions[0].slot_column],[2,"L"]);
});


test("dragging a lower edge moves following questions without rewriting their heights", () => {
  const p={subjective_questions:[{id:"a",kind:"calculation",height_mm:50},{id:"b",kind:"calculation",height_mm:60}]};
  const blocks=new Map([["a",{page_index:1,column_id:"p1-R",question_rect:{y:30,h:60}}],["b",{page_index:1,column_id:"p1-R",question_rect:{y:90,h:100}}]]);
  const change=boundaryResize(p,blocks,"a","b",10.2,230);
  assert.deepEqual(change,{delta:10,heights:{a:70},displayHeights:{a:70}});
  assert.equal(p.subjective_questions[0].height_mm,50);
  assert.equal(applyBoundaryResize(p,blocks,change),true);
  assert.deepEqual(p.subjective_questions.map(q=>[q.height_mm,q.slot_page,q.slot_column]),[[70,1,"R"],[60,1,"R"]]);
  assert.equal(p.subjective_questions[0].web_fixed_height,true);
});

test("a lower edge respects its minimum and can continue in the next column", () => {
  const p={subjective_questions:[{id:"a",kind:"fill"},{id:"b",kind:"fill"}]};
  const blocks=new Map([["a",{page_index:1,column_id:"p1-R",question_rect:{y:25,h:14}}],["b",{page_index:1,column_id:"p1-R",question_rect:{y:39,h:14}}]]);
  assert.deepEqual(boundaryResize(p,blocks,"a","b",-20,230),{delta:0,heights:{a:14},displayHeights:{a:14}});
  assert.deepEqual(boundaryResize(p,blocks,"a","b",5,230),{delta:5,heights:{a:19},displayHeights:{a:19}});
  const crossing=boundaryResize(p,blocks,"a",null,200,55);
  assert.deepEqual(crossing.continuation,{primary_height_mm:30,continuation_height_mm:184,pin_to_bottom:false});
  applyBoundaryResize(p,blocks,crossing);
  assert.deepEqual(p.subjective_questions[0].web_continuation,crossing.continuation);
});


test("moving to the previous page appends to its right column even after a left-column predecessor", () => {
  const p=questions(), locations=blocks();
  locations.set("q3",{page_index:1,column_id:"p1-L"});
  assert.equal(moveQuestion(p,locations,"q4","prev"),true);
  assert.deepEqual([p.subjective_questions[3].slot_page,p.subjective_questions[3].slot_column],[1,"R"]);
});

test("an auto-filled following question keeps its requested height while space contracts", () => {
  const p={layout_options:{fill_last_block:true},subjective_questions:[{id:"a",kind:"calculation",height_mm:60},{id:"b",kind:"calculation",height_mm:60}]};
  const blocks=new Map([["a",{page_index:1,column_id:"p1-R",question_rect:{y:25,h:60}}],["b",{page_index:1,column_id:"p1-R",question_rect:{y:85,h:160}}]]);
  const change=boundaryResize(p,blocks,"a","b",10,244);
  assert.deepEqual(change.heights,{a:70});
  assert.deepEqual(change.displayHeights,{a:70});
  applyBoundaryResize(p,blocks,change);
  assert.equal(p.subjective_questions[1].height_mm,60);
});

test("resizing before a continued question preserves that question and its continuation", () => {
  const project={layout_options:{fill_last_block:true},subjective_questions:[
    {id:"a",kind:"calculation",height_mm:50},
    {id:"b",kind:"calculation",height_mm:116},
  ]};
  const blocks=new Map([
    ["a",{page_index:1,column_id:"p1-R",question_rect:{x:0,y:104,w:158,h:50}}],
    ["b",{page_index:1,column_id:"p1-R",question_rect:{x:0,y:154,w:158,h:92},
      continuation:{page_index:2,question_rect:{x:0,y:16,w:158,h:26}}}],
  ]);
  const change=boundaryResize(project,blocks,"a","b",10,244);
  assert.equal(change.heights.a,60);
  assert.equal(change.heights.b,undefined);
  assert.equal(applyBoundaryResize(project,blocks,change),true);
  assert.equal(project.subjective_questions[1].height_mm,116);
});

test("pulling a continued question's primary end inward removes the detached tail", () => {
  const project={subjective_questions:[{id:"a",kind:"calculation",height_mm:116,
    web_continuation:{primary_height_mm:50,continuation_height_mm:66,pin_to_bottom:true}}]};
  const blocks=new Map([["a",{page_index:1,column_id:"p1-R",question_rect:{y:100,h:144}}]]);
  const change=boundaryResize(project,blocks,"a",null,-20,244);
  assert.equal(change.removeContinuation,true);
  applyBoundaryResize(project,blocks,change);
  assert.equal(project.subjective_questions[0].height_mm,124);
  assert.equal(project.subjective_questions[0].web_continuation,undefined);
});

test("a previous-page placement is settled once and its shared edge remains editable", () => {
  const project={subjective_questions:[
    {id:"third",kind:"calculation",height_mm:60,slot_page:2,slot_column:"R"},
    {id:"fourth",kind:"calculation",height_mm:70,slot_page:2,slot_column:"R",
      web_continuation:{primary_height_mm:50,continuation_height_mm:20,pin_to_bottom:true}},
  ]};
  const blocks=new Map([
    ["third",{page_index:2,column_id:"p2-R",question_rect:{y:22,h:170}}],
    ["fourth",{page_index:2,column_id:"p2-R",question_rect:{y:192,h:50},
      continuation:{page_index:3,column_id:"p3-L",question_rect:{y:22,h:20}}}],
  ]);
  settlePinnedStarts(project,blocks);
  assert.equal(project.subjective_questions[0].height_mm,170);
  assert.equal(project.subjective_questions[1].web_continuation.pin_to_bottom,false);
  const change=boundaryResize(project,blocks,"third","fourth",-20,242);
  applyBoundaryResize(project,blocks,change);
  assert.equal(project.subjective_questions[0].height_mm,150);
  applyContinuationResize(project,blocks,"fourth",0);
  assert.equal(project.subjective_questions[1].web_continuation,undefined);
  assert.equal(project.subjective_questions[1].height_mm,50);
});

test("dragging back does not freeze an overflowed follower in the next column", () => {
  const project={subjective_questions:[
    {id:"a",kind:"calculation",height_mm:150,slot_page:1,slot_column:"R"},
    {id:"b",kind:"calculation",height_mm:70,slot_page:1,slot_column:"R"},
  ]};
  const blocks=new Map([
    ["a",{page_index:1,column_id:"p1-R",question_rect:{y:22,h:220}}],
    ["b",{page_index:2,column_id:"p2-L",question_rect:{y:22,h:220}}],
  ]);
  freezeQuestionSlots(project,blocks);
  assert.equal(project.subjective_questions[1].slot_page,1);
  applyBoundaryResize(project,blocks,boundaryResize(project,blocks,"a",null,-100,242));
  assert.equal(project.subjective_questions[1].slot_page,1);
  assert.equal(project.subjective_questions[1].slot_column,"R");
});

test("moving a question drops its old continuation and reclaims placement whitespace", () => {
  const project={subjective_questions:[{id:"q",kind:"calculation",height_mm:170,
    web_placement_base_height_mm:60,web_continuation:{primary_height_mm:50,continuation_height_mm:120}}]};
  moveQuestion(project,new Map([["q",{page_index:2,column_id:"p2-R"}]]),"q","left");
  assert.equal(project.subjective_questions[0].height_mm,60);
  assert.equal(project.subjective_questions[0].web_continuation,undefined);
});

test("the lower edge snaps to the column end before creating a continuation", () => {
  const project={subjective_questions:[{id:"a",kind:"calculation",height_mm:50,web_fixed_height:true}]};
  const blocks=new Map([["a",{page_index:1,column_id:"p1-R",question_rect:{y:100,h:50}}]]);
  const snapped=boundaryResize(project,blocks,"a",null,83,240);
  assert.equal(snapped.heights.a,140);
  assert.equal(snapped.snapEnd,true);
  applyBoundaryResize(project,blocks,snapped);
  assert.equal(project.subjective_questions[0].web_fixed_height,undefined);
  const crossed=boundaryResize(project,blocks,"a",null,100,240);
  assert.equal(crossed.continuation.primary_height_mm,140);
  assert.equal(crossed.continuation.continuation_height_mm,16);
});


test("section scores sum objective counts and each subjective question once", () => {
  const project = {objective_sections:[
    {kind:"single", question_ids:["a","b","c"], score_per_question:1.5},
    {kind:"multi", question_ids:["d","e"], score_per_question:3},
    {kind:"judge", question_ids:[], score_per_question:10}],
    subjective_questions:[{id:"s", score:10, web_continuation:{primary_height_mm:30}}, {id:"f", score:2.5}]};
  const original = structuredClone(project);
  assert.deepEqual(sectionScoreTotals(project), {objective:10.5, subjective:12.5});
  assert.deepEqual(project, original);
  project.objective_sections[0].question_ids.pop();
  project.objective_sections[1].score_per_question = 4;
  project.subjective_questions[0].score = 15;
  assert.deepEqual(sectionScoreTotals(project), {objective:11, subjective:17.5});
  project.subjective_questions.splice(0, 1);
  project.objective_sections[1].question_ids = [];
  assert.deepEqual(sectionScoreTotals(project), {objective:3, subjective:2.5});
});

test("section scores handle empty papers, zero scores and decimal precision", () => {
  assert.deepEqual(sectionScoreTotals({objective_sections:[], subjective_questions:[]}), {objective:0, subjective:0});
  assert.deepEqual(sectionScoreTotals({objective_sections:[{question_ids:["a","b","c"], score_per_question:0.1}],
    subjective_questions:[{score:0.1},{score:0.2},{score:0}]}), {objective:0.3, subjective:0.3});
});


test("inline score parsing preserves decimal and zero scores and clamps bounds", () => {
  assert.equal(normalizeQuestionScore("12.5"), 12.5);
  assert.equal(normalizeQuestionScore("0"), 0);
  assert.equal(normalizeQuestionScore("-3"), 0);
  assert.equal(normalizeQuestionScore("1001"), 1000);
  for (const value of ["", " ", "abc", "Infinity", NaN]) assert.throws(() => normalizeQuestionScore(value), /有效分值/);
});

import {moveTiledQuestion,addTiledPage,tiledDragPosition,applyTiledBoundary,insertTiledQuestion} from '../web/static/tiled-editor.js';
function tiledFixture() {
  return {subjective_questions:['a','b','c','d'].map(id=>({id,kind:'short',hint:''})),
    web_tiling:{version:1,starts:{a:{page:1,side:'R',y:22},b:{page:2,side:'L',y:22},c:{page:2,side:'R',y:22},d:{page:3,side:'L',y:22}},
      end:{page:3,side:'R',y:242},minimums:{a:37,b:37,c:37,d:37},headers:{a:9,b:0,c:0,d:0},
      columns:Array.from({length:60},(_,i)=>({page:Math.floor(i/2)+1,side:i%2?'R':'L',top:22,bottom:242}))}};
}
test('tiled move splits the target column and removes the old terminal page',()=>{
  const p=tiledFixture();moveTiledQuestion(p,'d','prev');
  assert.deepEqual(p.web_tiling.starts.d,{page:2,side:'R',y:132});
  assert.deepEqual(p.web_tiling.end,{page:2,side:'R',y:242});
  assert.deepEqual(p.web_tiling.starts.b,{page:2,side:'L',y:22});
});
test('tiled move to right leaves earlier boundary continuous and shares with next question',()=>{
  const p=tiledFixture();moveTiledQuestion(p,'b','right');
  assert.deepEqual(p.web_tiling.starts.b,{page:2,side:'R',y:22});
  assert.deepEqual(p.web_tiling.starts.c,{page:2,side:'R',y:132});
  assert.deepEqual(p.web_tiling.starts.a,{page:1,side:'R',y:22});
});
test('nine millimetres cannot become a question start, and image size expands the snap zone',()=>{
  const p=tiledFixture();
  assert.deepEqual(tiledDragPosition(p,'c',2,233).position,{page:2,side:'R',y:22});
  p.subjective_questions[2].stem_image={data:'image',rect:[12,10,50,100]};
  assert.deepEqual(tiledDragPosition(p,'c',2,170).position,{page:2,side:'R',y:22});
  assert.deepEqual(tiledDragPosition(p,'c',2,120).position,{page:2,side:'L',y:120});
});
test('an impossible tiled move is atomic and never clips the image',()=>{
  const p=tiledFixture();p.subjective_questions[3].stem_image={data:'image',rect:[12,10,50,150]};
  const before=structuredClone(p);
  assert.throws(()=>moveTiledQuestion(p,'d','prev'),/空间不足/);
  assert.deepEqual(p,before);
});
test('terminal continuation retracts to previous column instead of preserving a thin tail',()=>{
  const p=tiledFixture();addTiledPage(p);
  const change=tiledDragPosition(p,null,7,31);
  applyTiledBoundary(p,null,change.position);
  assert.deepEqual(p.web_tiling.end,{page:4,side:'L',y:242});
  applyTiledBoundary(p,null,tiledDragPosition(p,null,6,31).position);
  assert.deepEqual(p.web_tiling.end,{page:3,side:'R',y:242});
});
test('last question cannot be dragged out of existence',()=>{
  const p=tiledFixture();
  assert.deepEqual(tiledDragPosition(p,null,4,22).position,{page:3,side:'L',y:59});
});
test('first question cannot move away and leave an unowned leading page',()=>{
  const p=tiledFixture(),before=structuredClone(p);
  assert.throws(()=>moveTiledQuestion(p,'a','next'),/没有可接管/);
  assert.deepEqual(p,before);
});
test('a new question splits only the added workspace',()=>{
  const p=tiledFixture();addTiledPage(p);
  insertTiledQuestion(p,'d',{id:'e',kind:'short',hint:''});
  assert.deepEqual(p.web_tiling.starts.e,{page:4,side:'R',y:22});
  assert.deepEqual(p.web_tiling.starts.d,{page:3,side:'L',y:22});
});
import {ensureBlanks,setFillTotal,setBlankScore,addBlank,removeBlank,toggleBlankBreak,distributeScore,resizeBlank,fillBoundaryChange,applyFillBoundary} from '../web/static/fill-editor.js';
const fillQuestion=()=>({id:'fill',kind:'fill',score:5});
test('fill blank migration and integer allocation never lose points',()=>{
  const q=fillQuestion();assert.equal(ensureBlanks(q)[0].score,5);
  addBlank(q,'b');addBlank(q,'c');assert.deepEqual(q.fill_blanks.map(b=>b.score),[2,2,1]);
  assert.deepEqual(distributeScore(2,[1,1,1]),[1,1,0]);
  for(let total=0;total<=20;total++)for(let count=1;count<=30;count++) {
    const a=distributeScore(total,Array(count).fill(1));
    assert.equal(a.reduce((a,b)=>a+b,0),total);assert.ok(Math.max(...a)-Math.min(...a)<=1);
  }
});
test('blank scores sum and total changes preserve proportional weights',()=>{
  const q=fillQuestion();addBlank(q,'b');setBlankScore(q,'b',5);setBlankScore(q,q.fill_blanks[0].id,1);
  assert.equal(q.score,6);setFillTotal(q,7);assert.deepEqual(q.fill_blanks.map(b=>b.score),[1,6]);
  setBlankScore(q,'b',2.5);assert.equal(q.score,3.5);addBlank(q,'c');
  assert.equal(Number(q.fill_blanks.reduce((s,b)=>s+b.score,0).toFixed(6)),3.5);
  assert.throws(()=>setBlankScore(q,'b',1000),/总分/);
});
test('delete and line breaks preserve IDs/order and require one remaining blank',()=>{
  const q=fillQuestion();addBlank(q,'b');addBlank(q,'c');
  toggleBlankBreak(q,'b');assert.equal(q.fill_blanks[1].break_before,true);
  toggleBlankBreak(q,'b',150);assert.equal(q.fill_blanks[1].break_before,false);
  assert.throws(()=>toggleBlankBreak(q,q.fill_blanks[0].id),/第二个/);
  removeBlank(q,'b');assert.deepEqual(q.fill_blanks.map(b=>b.score),[3,2]);
  assert.deepEqual(q.fill_blanks.map(b=>b.id),['fill-blank-1','c']);
  removeBlank(q,'c');assert.throws(()=>removeBlank(q,'fill-blank-1'),/至少保留/);
});
test('blank width drags hold the opposite edge and adjacent blank fixed',()=>{
  const q=fillQuestion();addBlank(q,'b');
  const slots=[{id:'fill-blank-1',row:0,x:24,w:40,left_limit:24,right_limit:64},{id:'b',row:0,x:68,w:40,left_limit:68,right_limit:108}];
  assert.deepEqual(resizeBlank(q,slots,'fill-blank-1','right',-10),{x:24,w:30});
  assert.equal(q.fill_blanks[1].gap_mm,10);
  assert.deepEqual(resizeBlank(q,slots,'b','left',15),{x:83,w:25});
  assert.deepEqual(resizeBlank(q,slots,'b','left',1000),{x:96,w:12});
  assert.deepEqual(resizeBlank(q,slots,'b','right',1000),{x:68,w:40});
});
test('blank limits reject malformed score and excess blanks',()=>{
  const q=fillQuestion();for(let i=1;i<30;i++)addBlank(q,`b${i}`);
  assert.throws(()=>addBlank(q,'too-many'),/30/);
  assert.throws(()=>distributeScore(NaN,[1]),/分值/);
  assert.throws(()=>setBlankScore(q,q.fill_blanks[0].id,-1),/分值/);
});
test('cancelling a manual-width break fits both rows without changing scores or later breaks',()=>{
  const q=fillQuestion();addBlank(q,'b');addBlank(q,'c');
  q.fill_blanks[0].width_mm=100;
  Object.assign(q.fill_blanks[1],{width_mm:90,gap_mm:8,break_before:true});
  Object.assign(q.fill_blanks[2],{width_mm:75,gap_mm:6,break_before:true});
  const before=structuredClone(q);
  toggleBlankBreak(q,'b',150);
  assert.equal(q.fill_blanks[1].break_before,false);
  assert.ok(q.fill_blanks[0].width_mm+4+q.fill_blanks[1].width_mm+q.fill_blanks[1].gap_mm<=114.001);
  assert.ok(q.fill_blanks.slice(0,2).every(b=>b.width_mm>=12));
  assert.deepEqual(q.fill_blanks[2],before.fill_blanks[2]);
  assert.deepEqual(q.fill_blanks.map(b=>[b.id,b.score]),before.fill_blanks.map(b=>[b.id,b.score]));
  assert.equal(q.score,before.score);
});
test('cancelling a break preserves manual dimensions when they already fit',()=>{
  const q=fillQuestion();addBlank(q,'b');
  Object.assign(q.fill_blanks[0],{width_mm:30,gap_mm:2});
  Object.assign(q.fill_blanks[1],{width_mm:40,gap_mm:3,break_before:true});
  const expected=structuredClone(q);expected.fill_blanks[1].break_before=false;
  toggleBlankBreak(q,'b',150);assert.deepEqual(q,expected);
});
test('an impossible break cancellation leaves widths and break state untouched',()=>{
  const q=fillQuestion();for(const id of ['b','c','d','e'])addBlank(q,id);
  q.fill_blanks[4].break_before=true;
  const before=structuredClone(q);
  assert.throws(()=>toggleBlankBreak(q,'e',100),/无法合并/);
  assert.deepEqual(q,before);
  assert.throws(()=>toggleBlankBreak(q,'e'),/等待预览/);
  assert.deepEqual(q,before);
});
test('cancelling a break with excess trailing blanks fits the selected blank first',()=>{
  const q=fillQuestion();for(const id of ['b','c','d','e','f'])addBlank(q,id);
  q.fill_blanks.forEach(b=>b.width_mm=20);q.fill_blanks[3].break_before=true;
  toggleBlankBreak(q,'d',120);
  assert.equal(q.fill_blanks[3].break_before,false);
  assert.ok(q.fill_blanks.slice(0,5).reduce((sum,b)=>sum+b.width_mm+b.gap_mm,16)<=84.001);
  assert.equal(q.fill_blanks[5].width_mm,20);
});
test('first non-fill top respects fill minimum but can move down and back up',()=>{
  const p={subjective_questions:[{id:'f',kind:'fill'},{id:'s',kind:'short'}],web_tiling:{
    starts:{s:{page:1,side:'R',y:101}},minimums:{f:14,s:37}}};
  const blocks=new Map([
    ['f',{page_index:1,column_id:'p1-R',question_rect:{y:87,h:14}}],
    ['s',{page_index:1,column_id:'p1-R',question_rect:{y:110,h:132}}],
  ]);
  const stopped=fillBoundaryChange(p,blocks,'s',80);
  assert.equal(stopped.y,101);assert.match(stopped.label,/前题的最小高度/);
  const down=fillBoundaryChange(p,blocks,'s',113);
  assert.equal(down.delta,12);applyFillBoundary(p,blocks,down);
  assert.equal(p.web_tiling.starts.s.y,113);assert.equal(p.subjective_questions[0].fill_height_mm,26);
  blocks.get('f').question_rect.h=26;blocks.get('s').question_rect={y:122,h:120};
  const up=fillBoundaryChange(p,blocks,'s',101);
  assert.equal(up.delta,-12);applyFillBoundary(p,blocks,up);
  assert.equal(p.web_tiling.starts.s.y,101);assert.equal(p.subjective_questions[0].fill_height_mm,14);
});

// A cloud subdirectory must not call the existing website's /api endpoints.
import {apiUrl} from "../web/static/api-path.js";
for (const [base, expected] of [
  ["http://127.0.0.1:8080/api-path.js", "http://127.0.0.1:8080/api/render"],
  ["https://example.test/answer-card/api-path.js", "https://example.test/answer-card/api/render"],
  ["https://example.test/school/cards/api-path.js", "https://example.test/school/cards/api/render"],
]) {
  test(`API URL stays with its editor: ${base}`, () => {
    assert.equal(apiUrl("/api/render", base), expected);
    assert.equal(apiUrl("api/render", base), expected);
  });
}
