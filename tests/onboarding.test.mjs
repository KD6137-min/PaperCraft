import test from 'node:test';
import assert from 'node:assert/strict';
import {TOUR_STEPS, clippedRect, cardPosition, nativeCall} from '../web/static/onboarding.js';
test('tour is bounded and ends with PDF export',()=>{
  assert.equal(TOUR_STEPS.length,16);assert.equal(TOUR_STEPS.at(-1).export,true);
  assert.ok(TOUR_STEPS.some(s=>s.text.includes('前 / 后')));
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

test('tour teaches native controls and real subjective menus separately',()=>{
  assert.deepEqual(TOUR_STEPS.filter(s=>s.native).map(s=>s.native),['files','history','help','pdf']);
  assert.ok(TOUR_STEPS.filter(s=>s.demo).length>=6);
  assert.ok(TOUR_STEPS.some(s=>s.demo==='fill-menu'));
  assert.ok(TOUR_STEPS.some(s=>s.demo==='fill-blank'));
  assert.ok(TOUR_STEPS.some(s=>s.native==='history' && s.text.includes('Ctrl+Z')));
  assert.ok(TOUR_STEPS.some(s=>s.native==='files' && s.text.includes('.jypaper')));
});
