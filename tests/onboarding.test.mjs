import test from 'node:test';
import assert from 'node:assert/strict';
import {TOUR_STEPS, clippedRect, cardPosition, nativeCall, leaderGeometry, needsTargetAction} from '../web/static/onboarding.js';
test('tour has only six specialist steps, with no routine file-menu walkthrough',()=>{
  assert.equal(TOUR_STEPS.length,6);
  assert.deepEqual(TOUR_STEPS.map(s=>s.id),['insert','pick-question','question-menu','resize','fill','layout']);
  assert.ok(TOUR_STEPS.some(s=>s.text.includes('前 / 后')));
  assert.equal(TOUR_STEPS.some(s=>s.native || s.export),false);
});
test('spotlight clips offscreen targets',()=>{
  assert.equal(clippedRect({left:-300,top:0,right:-20,bottom:100},1000,700),null);
  assert.deepEqual(clippedRect({left:10,top:10,right:400,bottom:850},1000,700),{left:8,top:8,right:405,bottom:692,width:397,height:684});
});
test('tooltip remains inside small and normal viewports',()=>{
  for(const width of [380,1000,1440])for(const rect of [null,{left:8,top:8,right:width-8,bottom:692},{left:10,top:50,right:300,bottom:150}]){
    const p=cardPosition(rect,{width:340,height:280},{width,height:700});
    assert.ok(p.left>=16 && p.top>=16 && p.left+340<=width-16 && p.top+280<=684);
  }
});
test('native first-use settings have bounded errors',async()=>{
  assert.equal(await nativeCall({hasSeen:cb=>cb(true)},'hasSeen'),true);
  await assert.rejects(nativeCall({},'hasSeen'));
  await assert.rejects(nativeCall({hasSeen:()=>{}},'hasSeen',[],10),/未响应/);
});

test('selection steps cannot advance before clicking, but missing types never trap the teacher',()=>{
  const pick=TOUR_STEPS.find(s=>s.id==='pick-question'),fill=TOUR_STEPS.find(s=>s.id==='fill');
  assert.equal(pick.advanceOnAction,true);assert.equal(fill.afterTarget,'.fill-action-card');
  for(const step of [pick,fill]){
    assert.equal(needsTargetAction(step,false,false),true);
    assert.equal(needsTargetAction(step,false,true),false);
    assert.equal(needsTargetAction(step,true,false),false);
    assert.ok(step.missing);
  }
  assert.equal(needsTargetAction(TOUR_STEPS[0],false,false),false);
  assert.equal(TOUR_STEPS.find(s=>s.id==='resize').animate,'drag');
});
test('direction arrows end inside the control from all four tooltip sides',()=>{
  const target={left:400,top:300,right:700,bottom:500};
  for(const card of [{left:20,top:300,right:350,bottom:550},{left:750,top:250,right:1080,bottom:500},{left:380,top:10,right:710,bottom:260},{left:380,top:540,right:710,bottom:790}]){
    const {path,end}=leaderGeometry(target,card);
    assert.ok(end.x>=target.left && end.x<=target.right && end.y>=target.top && end.y<=target.bottom);
    assert.ok(path.startsWith('M '));assert.equal(path.includes('NaN'),false);
  }
});

test('arrow tips stay inside even a thin highlighted filling line',()=>{
  const target={left:400,top:300,right:412,bottom:308};
  for(const card of [{left:10,top:200,right:350,bottom:500},{left:450,top:100,right:790,bottom:400},{left:350,top:0,right:690,bottom:280},{left:350,top:330,right:690,bottom:610}]){
    const {end}=leaderGeometry(target,card);
    assert.ok(end.x>=400&&end.x<=412&&end.y>=300&&end.y<=308);
  }
});
