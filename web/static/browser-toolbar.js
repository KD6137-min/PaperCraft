export function commandEnabled(command,state) {
  if(state.tour)return false;
  if(command==='recoverDraft')return !!state.canRecoverDraft;
  if(command==='about')return true;
  if(state.busy)return false;
  if(command==='undo')return !!state.canUndo;
  if(command==='redo')return !!state.canRedo;
  return true;
}

// Same callback contract as the native preference bridge; never fails page startup.
export function browserTourBridge(storage=()=>globalThis.localStorage) {
  const key='papercraft.onboarding.v1';
  return {
    hasSeen(callback){try{callback(storage().getItem(key)==='seen');}catch{callback(true);}},
    finish(outcome,callback){
      if(!['completed','skipped'].includes(outcome)){callback(false);return;}
      try{storage().setItem(key,'seen');callback(true);}catch{callback(false);}
    },
  };
}

export class BrowserToolbar {
  constructor(root,command){
    this.root=root;this.command=command;this.opened=null;
    this.triggers=[...root.querySelectorAll('.web-menu-trigger')];
    root.hidden=false;
    for(const trigger of this.triggers){
      trigger.addEventListener('click',()=>this.opened===trigger?this.close():this.open(trigger));
      trigger.addEventListener('pointerenter',()=>{if(this.opened && this.opened!==trigger)this.open(trigger);});
      trigger.addEventListener('keydown',event=>{
        if(['ArrowDown','ArrowUp'].includes(event.key)){event.preventDefault();event.stopPropagation();this.open(trigger);const items=this.items();items[event.key==='ArrowUp'?items.length-1:0]?.focus();}
      });
    }
    root.addEventListener('click',event=>{
      const item=event.target.closest('[data-command],[role="menuitem"]');
      if(!item || item.disabled)return;
      this.close();
      if(item.dataset.command)this.command(item.dataset.command);
    });
    root.addEventListener('keydown',event=>{
      if(!this.opened)return;
      const items=this.items(),index=items.indexOf(document.activeElement);
      if(event.key==='Escape'){event.preventDefault();event.stopPropagation();this.close(true);}
      else if(event.key==='Tab')this.close();
      else if(['ArrowLeft','ArrowRight'].includes(event.key)){
        event.preventDefault();const next=(this.triggers.indexOf(this.opened)+(event.key==='ArrowRight'?1:-1)+this.triggers.length)%this.triggers.length;
        this.open(this.triggers[next]);this.items()[0]?.focus();
      } else if(['ArrowDown','ArrowUp','Home','End'].includes(event.key) && items.length){
        event.preventDefault();let next=event.key==='Home'?0:event.key==='End'?items.length-1:(index+(event.key==='ArrowDown'?1:-1)+items.length)%items.length;
        items[next].focus();
      }
    });
    document.addEventListener('pointerdown',event=>{if(!event.target.closest('.web-menu'))this.close();});
    window.addEventListener('blur',()=>this.close());
  }
  items(){return this.opened?[...document.getElementById(this.opened.getAttribute('aria-controls')).querySelectorAll('button:not(:disabled)')]:[];}
  open(trigger){this.close();this.opened=trigger;trigger.setAttribute('aria-expanded','true');document.getElementById(trigger.getAttribute('aria-controls')).hidden=false;}
  close(focus=false){if(!this.opened)return;const trigger=this.opened;document.getElementById(trigger.getAttribute('aria-controls')).hidden=true;trigger.setAttribute('aria-expanded','false');this.opened=null;if(focus)trigger.focus();}
  sync(state){
    for(const element of this.root.querySelectorAll('[data-web-action]')){
      const command=element.dataset.webAction;
      element.disabled=!commandEnabled(command,state);
      if(command==='undo'||command==='redo')element.title=(command==='undo'?'撤销':'重做')+(state[command+'Label']?'：'+state[command+'Label']:'')+(command==='undo'?'（Ctrl+Z）':'（Ctrl+Y）');
    }
    for(const trigger of this.triggers)trigger.disabled=state.tour;
    if(state.tour)this.close();
  }
}
