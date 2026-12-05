// Read-only spotlight tour. No project mutation and no browser-storage flag.
export const TOUR_STEPS = [
  {target:'.workspace',title:'这里制作的是空白答题卡',text:'供学生填写答案，不是出题工具。黑框、定位块和二维码用于识别，请保留。左边设置，右边实时预览。'},
  {target:'.basic-info',title:'先填写基本信息',text:'填写抬头、课程、班级和目标总分，右侧会同步更新。左侧菜单可以上下滚动。'},
  {target:'#objectivePanel',title:'设置客观题',text:'新建时提供 20 道单选题。可以调整数量和分值，添加多选、判断，或删除不需要的题型。'},
  {target:'#subjectivePanel .add-row',title:'主观题按位置添加',text:'先选中已有题目，再选择“前 / 后”和题型，最后点击“添加”。题号自动重排；每题和每个填空的分值可在左侧修改。'},
  {target:'.paper-page .hit-block',title:'点击题目，再调整布局',text:'在预览中点击题目打开操作菜单。选中后可以拖动边缘调整空间；填空的填写线也可以调整。续答区会标明所属题目。'},
  {target:'.paper-actions',title:'需要时再自动排版',text:'自动排版会覆盖手动调整的高度和位置，操作前会提示确认。新增一页会扩展答题空间。'},
  {target:'#scoreSummary',title:'最后核对总分',text:'这里显示当前总分和目标总分。不足或超出目标时显示红色，导出前记得核对。'},
  {target:'#exportPdf',title:'导出 PDF，交给学生作答',text:'导出 PDF 用于查看和打印；保存为 .jypaper 则可以以后继续编辑。需要时，可从“帮助 → 新手引导”重新查看。',export:true},
];
export function clippedRect(rect,width,height,pad=5) {
  if(!rect)return null;
  const left=Math.max(8,rect.left-pad),top=Math.max(8,rect.top-pad);
  const right=Math.min(width-8,rect.right+pad),bottom=Math.min(height-8,rect.bottom+pad);
  return right>left && bottom>top?{left,top,right,bottom,width:right-left,height:bottom-top}:null;
}
export function cardPosition(rect,card,viewport) {
  const margin=16,gap=18,w=viewport.width,h=viewport.height;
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
export class DesktopTour {
  constructor({ready,notify,beforeStart=()=>{},bridge=window.__paperOnboardingBridge}) {
    this.ready=ready;this.notify=notify;this.beforeStart=beforeStart;this.bridge=bridge;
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
    } catch { /* Editing must remain available even if preference storage fails. */ }
    finally {this.checking=false;}
  }
  start() {
    if(this.active)return true;
    if(!this.ready() || document.querySelector('dialog[open]'))return false;
    document.activeElement?.blur();
    this.beforeStart();
    this.previousFocus=document.activeElement;
    this.scrolls=[...document.querySelectorAll('.sidebar-scroll,#canvasScroll')].map(el=>[el,el.scrollLeft,el.scrollTop]);
    this.active=true;this.index=0;
    const dialog=document.createElement('dialog');dialog.id='onboarding';dialog.className='tour-overlay';
    dialog.setAttribute('aria-label','答题卡生成器新手引导');
    dialog.innerHTML=`<div class="tour-shade shade-top"></div><div class="tour-shade shade-left"></div><div class="tour-shade shade-right"></div><div class="tour-shade shade-bottom"></div>
      <div class="tour-focus" aria-hidden="true"></div>
      <section class="tour-card" aria-labelledby="tourTitle" aria-describedby="tourText">
        <div class="tour-heading"><span class="tour-kicker">快速上手</span><button type="button" id="tourSkip">跳过</button></div>
        <div aria-live="polite" aria-atomic="true"><h2 id="tourTitle"></h2><p id="tourText"></p></div>
        <div class="tour-footer"><span id="tourProgress"></span><div><button type="button" id="tourBack">上一步</button><button type="button" id="tourNext">下一步</button></div></div>
        <p class="tour-footnote">仅介绍操作，不会修改当前答题卡</p>
      </section>`;
    document.body.append(dialog);this.dialog=dialog;
    this.query=id=>dialog.querySelector(id);
    this.query('#tourSkip').onclick=()=>this.finish('skipped');
    this.query('#tourBack').onclick=()=>this.go(-1);
    this.query('#tourNext').onclick=()=>this.index===TOUR_STEPS.length-1?this.finish('completed'):this.go(1);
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
  go(delta) {const next=this.index+delta;if(next<0||next>=TOUR_STEPS.length)return;this.index=next;this.showStep();}
  target() {
    const step=TOUR_STEPS[this.index];
    const target=document.querySelector(step.target);
    if(!target || !target.getClientRects().length)return null;
    return target;
  }
  showStep() {
    const step=TOUR_STEPS[this.index];this.dialog.dataset.step=String(this.index);
    this.query('#tourTitle').textContent=step.title;this.query('#tourText').textContent=step.text;
    this.query('#tourProgress').textContent=`${this.index+1} / ${TOUR_STEPS.length}`;
    this.query('#tourBack').disabled=this.index===0;this.query('#tourNext').textContent=this.index===TOUR_STEPS.length-1?'开始使用':'下一步';
    this.target()?.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'});
    this.query('#tourNext').focus({preventScroll:true});this.position();this.reposition();
    // A future native toolbar can highlight its export icon through this hook.
    this.bridge?.then(b=>b?.highlightExport?.(Boolean(step.export))).catch(()=>{});
  }
  position() {
    const width=window.innerWidth,height=window.innerHeight;
    let r=this.target()?.getBoundingClientRect();
    // Clip highlights to visible scroll containers, never light an offscreen panel.
    for(let parent=this.target()?.parentElement; r && parent && parent!==document.body;parent=parent.parentElement){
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
    const card=this.query('.tour-card'),position=cardPosition(r,card.getBoundingClientRect(),{width,height});
    Object.assign(card.style,{left:`${position.left}px`,top:`${position.top}px`});
  }
  async finish(outcome) {
    if(!this.active)return;
    this.active=false;this.seen=true;
    cancelAnimationFrame(this.frame);this.frame=0;
    this.observer.disconnect();this.mutations.disconnect();window.removeEventListener('resize',this.reposition);document.removeEventListener('scroll',this.reposition,true);
    this.dialog.close();this.dialog.remove();
    for(const [el,x,y] of this.scrolls)el.scrollTo(x,y);
    if(this.previousFocus?.isConnected)this.previousFocus.focus({preventScroll:true});
    try {const bridge=await this.bridge;bridge?.highlightExport?.(false);if(!bridge || !await nativeCall(bridge,'finish',[outcome]))throw new Error('write failed');}
    catch {this.notify('引导已关闭，但未能记录首次使用状态。可从帮助菜单重新查看。');}
  }
}
