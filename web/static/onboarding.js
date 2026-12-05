// Guided selection is interactive; document content is never changed.
export const TOUR_STEPS = [
  {id:'welcome',welcome:true,title:'欢迎使用答题卡生成器',text:'本应用用于制作供学生作答的空白答题卡，不是出题工具。设置题量和分值、调整答题空间后，即可导出 PDF 打印。接下来用几个关键操作，带你熟悉界面。'},
  {id:'objective',group:1,target:'#objectivePanel',title:'客观题，在这里设置',text:'新建答题卡默认提供 20 道单选题，可直接修改题量和每题分值。右上“添加题型”可加多选、判断；垃圾桶删除对应题型。框底显示客观题总分。'},
  {id:'insert-position',group:2,substep:1,demo:'insert-pick',target:'[data-tour-target]',title:'① 先在下方选中一个位置',text:'先点击下方题目列表中的一道题，作为插入位置。不是先点“添加”：下一步的“前 / 后”是相对于这道选中的题。',interactive:true,advanceOnAction:true,actionLabel:'点击题号，选定位置',missing:'当前没有主观题，可直接从题型开始添加第一题，不需要选择已有位置。'},
  {id:'insert-side',group:2,substep:2,demo:'insert-side',target:'.position-switch',title:'② 再选在它的前面或后面',text:'点击“前”或“后”，决定新题放在刚才选中题目的哪一侧。当前只是演练，不会新增题目。',interactive:true,control:'position',advanceOnAction:true,actionLabel:'选择前或后'},
  {id:'insert-kind',group:2,substep:3,demo:'insert-kind',target:'#newQuestionKind',title:'③ 选择要添加的题型',text:'打开这里的题型选项，选择填空、简答等题型。选好题型后，还需要点“添加”，才会真正新增题目。',interactive:true,control:'select',advanceOnAction:true,actionLabel:'选择题型'},
  {id:'insert-add',group:2,substep:4,demo:'insert-add',target:'#addQuestion',title:'④ 最后才点击添加',text:'位置、前后、题型都选好后，点击“添加”。正式使用时会插入新题，题号自动重排；本次点击只完成演练，不新增题目。',interactive:true,advanceOnAction:true,actionLabel:'点击添加，完成演练'},
  {id:'pick-question',group:3,demo:'short-pick',target:'[data-tour-target]',title:'点一下这道题',text:'请点击箭头指向的题目区域，打开它的操作菜单。不是点击左侧题目列表。',interactive:true,advanceOnAction:true,actionLabel:'点击这道题',missing:'当前没有可演示的非填空主观题。以后在预览区点击简答等题目，就能打开操作菜单。'},
  {id:'question-menu',group:4,demo:'short-menu',target:'.action-card',title:'在这里改分值、题图和位置',text:'分值在左上，题目提示在下方。“上传题图”添加图片；方向按钮移动题目的页栏位置。调整答题高度不用这些按钮，下一步看拖动。',missing:'当前没有可演示的非填空主观题菜单，可以继续了解拖动方法。'},
  {id:'resize',group:5,demo:'short-drag',target:'[data-tour-target]',title:'拖动边缘，调整答题空间',text:'看指针示范：按住下沿，上拉缩小、下拉增大；上沿同理。相邻题目会重新分配空间，跨栏续答仍属于原题。',animate:'drag',missing:'当前没有可演示的主观题边缘。选中题目后，可拖动上下沿调整答题空间。'},
  {id:'fill',group:6,demo:'fill-pick',target:'[data-tour-target]',title:'填空题，要先点到具体的空',text:'请点击箭头指向的填写线，查看这个空的操作菜单。',interactive:true,actionLabel:'点击这条填写线',afterTarget:'.fill-action-card',afterTitle:'整题操作和单个空，分开看',afterText:'只有一空时改本题分值；多空时也可改此空分值。“新增一空”均分总分；“移到下一行”让此空及后面的空一起换行。可拖左右边线改线长，删除此空不等于删除整题。',missing:'当前没有可演示的填空题。以后点击某条填写线，可改分、加空、换行或删除单个空。'},
  {id:'layout',group:7,target:'#autoLayout',title:'自动排版前，留意这件事',text:'自动排版会覆盖手动调整的高度和页栏位置，点击后会再次确认。完成后检查左侧底部总分：不足或超出目标会变红。'},
];
export function stepProgress(step) {return step.welcome?'':`${step.group} / 7`;}
export function clippedRect(rect,width,height,pad=5) {
  if(!rect)return null;
  const left=Math.max(8,rect.left-pad),top=Math.max(8,rect.top-pad);
  const right=Math.min(width-8,rect.right+pad),bottom=Math.min(height-8,rect.bottom+pad);
  return right>left && bottom>top?{left,top,right,bottom,width:right-left,height:bottom-top}:null;
}
export function cardPosition(rect,card,viewport) {
  const margin=16,gap=28,w=viewport.width,h=viewport.height;
  const candidates=rect?[
    {left:rect.right+gap,top:rect.top},
    {left:rect.left-card.width-gap,top:rect.top},
    {left:rect.left,top:rect.bottom+gap},
    {left:rect.left,top:rect.top-card.height-gap},
  ]:[];
  const p=candidates.find(p=>p.left>=margin && p.top>=margin && p.left+card.width<=w-margin && p.top+card.height<=h-margin)
    || {left:(w-card.width)/2,top:rect?Math.max(margin,h-card.height-margin):margin+30};
  return {left:Math.max(margin,Math.min(p.left,w-card.width-margin)),top:Math.max(margin,Math.min(p.top,h-card.height-margin))};
}
export function nativeCall(bridge,method,args=[],timeout=4000) {
  return new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>reject(new Error('本机引导设置未响应')),timeout);
    try {bridge[method](...args,value=>{clearTimeout(timer);resolve(value);});}
    catch(error){clearTimeout(timer);reject(error);}
  });
}
// Connect the nearest tooltip edge to the highlighted control, in viewport pixels.
export function leaderGeometry(target,card) {
  const clamp=(n,a,b)=>Math.max(a,Math.min(n,b));
  const tx=(target.left+target.right)/2,ty=(target.top+target.bottom)/2;
  const ix=Math.min(10,(target.right-target.left)/2),iy=Math.min(10,(target.bottom-target.top)/2);
  let start,end;
  if(card.right<=target.left){start={x:card.right+2,y:clamp(ty,card.top+20,card.bottom-20)};end={x:target.left+ix,y:ty};}
  else if(card.left>=target.right){start={x:card.left-2,y:clamp(ty,card.top+20,card.bottom-20)};end={x:target.right-ix,y:ty};}
  else if(card.bottom<=target.top){start={x:clamp(tx,card.left+20,card.right-20),y:card.bottom+2};end={x:tx,y:target.top+iy};}
  else {start={x:clamp(tx,card.left+20,card.right-20),y:card.top-2};end={x:tx,y:target.bottom-iy};}
  const mx=(start.x+end.x)/2;
  return {path:`M ${start.x} ${start.y} C ${mx} ${start.y}, ${mx} ${end.y}, ${end.x} ${end.y}`,end};
}
export function needsTargetAction(step,unavailable,activated) {return !!step.interactive && !unavailable && !activated;}
export class DesktopTour {
  constructor({ready,notify,beforeStart=()=>{},prepareStep=()=>true,activateStep=()=>false,afterFinish=()=>{},changed=()=>{},bridge=window.__paperOnboardingBridge}) {
    Object.assign(this,{ready,notify,beforeStart,prepareStep,activateStep,afterFinish,changed,bridge});
    this.index=0;this.active=false;this.seen=null;this.checking=false;this.frame=0;
  }
  async considerAutoStart() {
    if(this.seen===true || this.active || this.checking || !this.ready())return;
    this.checking=true;
    try {
      const bridge=await Promise.race([this.bridge,new Promise((_,reject)=>setTimeout(()=>reject(new Error('引导通信未就绪')),4000))]);
      if(!bridge)return;
      if(this.seen===null)this.seen=await nativeCall(bridge,'hasSeen');
      if(!this.seen && this.ready())this.start();
    } catch { /* Editing stays available if preference storage fails. */ }
    finally {this.checking=false;}
  }
  start() {
    if(this.active)return true;
    if(!this.ready() || document.querySelector('dialog[open]'))return false;
    this.previousFocus=document.activeElement;document.activeElement?.blur();
    this.scrolls=[...document.querySelectorAll('.sidebar-scroll,#canvasScroll')].map(el=>[el,el.scrollLeft,el.scrollTop]);
    this.beforeStart();this.active=true;this.index=0;this.changed();
    const dialog=document.createElement('dialog');dialog.id='onboarding';dialog.className='tour-overlay';
    dialog.setAttribute('aria-label','答题卡关键操作引导');
    dialog.innerHTML=`<div class="tour-shade shade-top"></div><div class="tour-shade shade-left"></div><div class="tour-shade shade-right"></div><div class="tour-shade shade-bottom"></div>
      <div class="tour-focus" aria-hidden="true"></div>
      <svg class="tour-leader" aria-hidden="true"><defs><marker id="tourArrow" markerWidth="9" markerHeight="9" refX="7" refY="4.5" orient="auto"><path d="M1 1 L7 4.5 L1 8" fill="none" stroke="#ffcc72" stroke-width="1.7"/></marker></defs><path class="tour-leader-path" fill="none" stroke="#ffcc72" stroke-width="2.5" marker-end="url(#tourArrow)"/></svg>
      <button id="tourHotspot" class="tour-hotspot" type="button" hidden><span class="tour-click-ring" aria-hidden="true"></span><span class="tour-click-badge"></span></button>
      <div id="tourChoices" class="tour-choices" hidden><button type="button" data-tour-side="before">前</button><button type="button" data-tour-side="after">后</button></div>
      <select id="tourSelect" class="tour-select" aria-label="选择要添加的题型" hidden></select>
      <div class="tour-drag-demo" aria-hidden="true" hidden><div class="tour-drag-area"></div><div class="tour-drag-moving"><div class="tour-drag-line"></div><svg class="tour-drag-cursor" viewBox="0 0 32 40"><path d="M8 20V5a3 3 0 0 1 6 0v10-3a3 3 0 0 1 5 0v3-1a3 3 0 0 1 5 0v3a3 3 0 0 1 5 1v10c0 7-5 10-11 10-5 0-8-3-10-6L3 24a3 3 0 0 1 5-4z" fill="white" stroke="#b87915" stroke-width="2"/></svg></div><span class="tour-drag-caption">下沿示范 · 上沿同理</span></div>
      <section class="tour-card" aria-labelledby="tourTitle" aria-describedby="tourText">
        <div class="tour-heading"><span class="tour-kicker">关键操作 · 约一分钟</span><button type="button" id="tourSkip">跳过</button></div>
        <div class="tour-substeps" hidden aria-label="添加主观题的四小步"></div>
        <div aria-live="polite" aria-atomic="true"><h2 id="tourTitle"></h2><p id="tourText"></p></div>
        <button id="tourMotion" type="button" hidden>暂停动效</button>
        <div class="tour-footer"><span id="tourProgress"></span><div><button type="button" id="tourBack">上一步</button><button type="button" id="tourNext">下一步</button></div></div>
        <p class="tour-footnote">演练不新增题目，也不修改答题卡内容</p>
      </section>`;
    document.body.append(dialog);this.dialog=dialog;this.query=id=>dialog.querySelector(id);
    this.query('#tourSkip').onclick=()=>this.finish('skipped');
    this.query('#tourBack').onclick=()=>this.go(-1);
    this.query('#tourNext').onclick=()=>{if(this.pending())return;this.index===TOUR_STEPS.length-1?this.finish('completed'):this.go(1);};
    this.query('#tourHotspot').onclick=()=>this.activateTarget();
    this.query('#tourChoices').onclick=event=>{const value=event.target.dataset.tourSide;if(value)this.activateTarget({value});};
    this.query('#tourSelect').onchange=event=>{if(event.target.value)this.activateTarget({value:event.target.value});};
    this.query('#tourMotion').onclick=()=>{this.motionPaused=!this.motionPaused;this.updateMotion();};
    dialog.addEventListener('click',event=>event.stopPropagation());
    dialog.addEventListener('cancel',event=>{event.preventDefault();this.finish('skipped');});
    dialog.addEventListener('keydown',event=>{
      if(event.key==='ArrowRight'){event.preventDefault();this.query('#tourNext').click();}
      else if(event.key==='ArrowLeft'){event.preventDefault();this.go(-1);}
      else if((event.ctrlKey||event.metaKey)&&['s','z','y','o','n'].includes(event.key.toLowerCase())){event.preventDefault();event.stopPropagation();}
    });
    this.reposition=()=>{if(!this.frame)this.frame=requestAnimationFrame(()=>{this.frame=0;if(this.active)this.position();});};
    window.addEventListener('resize',this.reposition);document.addEventListener('scroll',this.reposition,true);
    this.observer=new ResizeObserver(this.reposition);this.observer.observe(document.documentElement);this.observer.observe(this.query('.tour-card'));
    this.mutations=new MutationObserver(this.reposition);this.mutations.observe(document.querySelector('#pages'),{childList:true});
    dialog.showModal();this.showStep();return true;
  }
  pending() {return needsTargetAction(TOUR_STEPS[this.index],this.unavailable,this.activated);}
  go(delta) {if(delta>0 && this.pending())return;const next=this.index+delta;if(next<0||next>=TOUR_STEPS.length)return;this.index=next;this.showStep();}
  target() {
    const step=TOUR_STEPS[this.index];if(this.unavailable || !step.target)return null;
    const target=document.querySelector(this.activated && step.afterTarget?step.afterTarget:step.target);
    return target?.getClientRects().length?target:null;
  }
  showStep() {
    const step=TOUR_STEPS[this.index];this.activated=false;
    this.unavailable=this.prepareStep(step)===false;this.dialog.dataset.step=String(this.index);this.dialog.dataset.stepId=step.id;this.dialog.dataset.demo=step.demo||'';
    this.reducedMotion=window.matchMedia('(prefers-reduced-motion: reduce)').matches;this.motionPaused=this.reducedMotion;
    if(step.control==='select'){
      this.query('#tourSelect').innerHTML=document.querySelector(step.target).innerHTML;
      this.query('#tourSelect').value='';
    }
    this.updateContent();
    if(!this.target()?.closest('.action-card'))this.target()?.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
    (this.pending()?this.query(step.control==='select'?'#tourSelect':step.control==='position'?'#tourChoices button':'#tourHotspot'):this.query('#tourNext')).focus({preventScroll:true});
    this.position();this.reposition();
    window.__paperDesktopBridge?.then(b=>{if(this.active)b?.highlightTour?.('body');}).catch(()=>{});
  }
  activateTarget(detail={}) {
    if(!this.active || !this.pending())return;
    const step=TOUR_STEPS[this.index];
    if(this.activateStep(step,detail)!==true){this.notify('当前题目暂不可用，可跳过引导后重试。');return;}
    this.activated=true;
    if(step.advanceOnAction){this.go(1);return;}
    this.updateContent();this.query('#tourNext').focus({preventScroll:true});this.position();this.reposition();
  }
  updateContent() {
    const step=TOUR_STEPS[this.index],pending=this.pending();
    this.dialog.dataset.awaiting=String(pending);
    this.query('#tourTitle').textContent=this.activated && step.afterTitle?step.afterTitle:step.title;
    this.query('#tourText').textContent=this.unavailable?step.missing:(this.activated && step.afterText?step.afterText:step.text);
    this.query('#tourProgress').textContent=stepProgress(step);
    this.dialog.classList.toggle('tour-welcome',!!step.welcome);
    this.query('.tour-kicker').textContent=step.welcome?'从一张空白答题卡开始':'关键操作';
    this.query('#tourSkip').textContent=step.welcome?'直接使用':'跳过';
    this.query('.tour-footnote').hidden=!!step.welcome;
    const substeps=this.query('.tour-substeps');substeps.hidden=!step.substep;
    substeps.innerHTML=step.substep?['选位置','选前后','选题型','添加'].map((label,i)=>`<span class="${i+1===step.substep?'current':i+1<step.substep?'done':''}" ${i+1===step.substep?'aria-current="step"':''}>${i+1}. ${label}</span>`).join(''):'';
    this.query('#tourBack').hidden=!!step.welcome;
    this.query('#tourBack').disabled=this.index===0;
    this.query('#tourNext').disabled=pending;this.query('#tourNext').textContent=pending?'按箭头操作':step.welcome?'开始引导':this.index===TOUR_STEPS.length-1?'完成引导':'下一步';
    this.query('#tourChoices').hidden=!pending || step.control!=='position';
    this.query('#tourSelect').hidden=!pending || step.control!=='select';
    this.query('#tourHotspot').hidden=!pending || !!step.control;this.query('#tourHotspot').setAttribute('aria-label',step.actionLabel||'选择题目');
    this.query('.tour-click-badge').textContent=step.actionLabel||'';
    const motion=step.animate==='drag' && !this.unavailable;
    this.query('.tour-drag-demo').hidden=!motion;this.query('#tourMotion').hidden=!motion;this.updateMotion();
  }
  updateMotion() {
    this.query('.tour-drag-demo').classList.toggle('paused',this.motionPaused);
    this.query('#tourMotion').disabled=this.reducedMotion;
    this.query('#tourMotion').textContent=this.reducedMotion?'系统已启用减少动态效果':this.motionPaused?'播放动效':'暂停动效';
    this.query('#tourMotion').setAttribute('aria-pressed',String(this.motionPaused));
  }
  position() {
    const width=window.innerWidth,height=window.innerHeight,target=this.target(),step=TOUR_STEPS[this.index];
    let r=target?.getBoundingClientRect();
    const edgeY=step.animate==='drag' && r?(r.top+r.bottom)/2:null;
    if(edgeY!==null)r={left:r.left,right:r.right,top:edgeY-100,bottom:edgeY+32};
    for(let parent=target?.parentElement;r && parent && parent!==document.body;parent=parent.parentElement){
      if(edgeY!==null && parent.classList.contains('paper-page'))continue;
      const style=getComputedStyle(parent);
      if(/auto|scroll|hidden/.test(style.overflow+style.overflowY+style.overflowX)){
        const p=parent.getBoundingClientRect();r={left:Math.max(r.left,p.left),top:Math.max(r.top,p.top),right:Math.min(r.right,p.right),bottom:Math.min(r.bottom,p.bottom)};
      }
    }
    r=clippedRect(r,width,height);
    const bounds=r||{left:0,top:0,right:0,bottom:0,width:0,height:0};
    const set=(selector,x,y,w,h)=>Object.assign(this.query(selector).style,{left:`${x}px`,top:`${y}px`,width:`${Math.max(0,w)}px`,height:`${Math.max(0,h)}px`});
    set('.shade-top',0,0,width,bounds.top);set('.shade-left',0,bounds.top,bounds.left,bounds.height);
    set('.shade-right',bounds.right,bounds.top,width-bounds.right,bounds.height);set('.shade-bottom',0,bounds.bottom,width,height-bounds.bottom);
    this.query('.tour-focus').hidden=!r;set('.tour-focus',bounds.left,bounds.top,bounds.width,bounds.height);
    set('#tourHotspot',bounds.left,bounds.top,bounds.width,bounds.height);
    for(const selector of ['#tourChoices','#tourSelect'])set(selector,bounds.left+5,bounds.top+5,bounds.width-10,bounds.height-10);
    const card=this.query('.tour-card'),position=step.welcome?{left:Math.max(16,(width-card.offsetWidth)/2),top:Math.max(16,(height-card.offsetHeight)/2)}:cardPosition(r,card.getBoundingClientRect(),{width,height});
    Object.assign(card.style,{left:`${position.left}px`,top:`${position.top}px`});
    const leader=this.query('.tour-leader');leader.style.display=r?'block':'none';leader.setAttribute('viewBox',`0 0 ${width} ${height}`);
    if(r){
      const {path,end}=leaderGeometry(r,card.getBoundingClientRect());this.query('.tour-leader-path').setAttribute('d',path);
      Object.assign(this.query('.tour-click-ring').style,{left:`${end.x-r.left}px`,top:`${end.y-r.top}px`});
      Object.assign(this.query('.tour-click-badge').style,{left:`${Math.min(Math.max(8,end.x-r.left-60),Math.max(8,r.width-150))}px`,top:`${Math.min(Math.max(8,end.y-r.top+20),Math.max(8,r.height-38))}px`});
      if(edgeY!==null){
        set('.tour-drag-demo',r.left+8,r.top+6,Math.max(40,r.width-16),r.height-12);
        this.query('.tour-drag-demo').style.setProperty('--edge-y',`${Math.max(48,Math.min(r.height-24,edgeY-r.top-6))}px`);
      }
    }
  }
  async finish(outcome) {
    if(!this.active)return;
    this.active=false;this.seen=true;this.changed();cancelAnimationFrame(this.frame);this.frame=0;
    this.observer.disconnect();this.mutations.disconnect();window.removeEventListener('resize',this.reposition);document.removeEventListener('scroll',this.reposition,true);
    this.dialog.close();this.dialog.remove();this.afterFinish();
    for(const [el,x,y] of this.scrolls)el.scrollTo(x,y);
    if(this.previousFocus?.isConnected)this.previousFocus.focus({preventScroll:true});
    window.__paperDesktopBridge?.then(b=>{if(!this.active)b?.highlightTour?.('');}).catch(()=>{});
    try {const bridge=await this.bridge;if(!bridge || !await nativeCall(bridge,'finish',[outcome]))throw new Error('write failed');}
    catch {this.notify('引导已关闭，但未能记录首次使用状态。可从帮助菜单重新查看。');}
  }
}
