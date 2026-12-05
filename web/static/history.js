// Document history, not browser text undo. Immutable snapshots share image bytes.
export class ProjectHistory {
  constructor({limit=100,byteLimit=32*1024*1024,clock=()=>Date.now()}={}) {
    this.limit=limit;this.byteLimit=byteLimit;this.clock=clock;this.clear();
  }
  clear(){this.entries=[];this.index=-1;this.images=new Map();this.byData=new Map();this.nextImage=1;this.saved=null;this.pending=new Set();this.breakGroup();}
  encode(project){
    const images=new Set();
    const state=JSON.stringify(project,(key,value)=>{
      if(key==='revision')return undefined;
      if(key==='stem_image' && typeof value?.data==='string' && value.data){
        let id=this.byData.get(value.data);
        if(!id){id=this.nextImage++;this.images.set(id,value.data);this.byData.set(value.data,id);}
        images.add(id);return {...value,data:{$historyImage:id}};
      }
      return value;
    });
    return {state,images:[...images]};
  }
  decode(entry){return JSON.parse(entry.state,(key,value)=>key==='data' && value?.$historyImage?this.images.get(value.$historyImage):value);}
  reset(project,{saved=true}={}){this.clear();this.entries=[{...this.encode(project),label:'初始状态'}];this.index=0;if(saved)this.saved=this.entries[0];}
  get current(){return this.entries[this.index];}
  get canUndo(){return this.index>0;}
  get canRedo(){return this.index>=0 && this.index<this.entries.length-1;}
  get undoLabel(){return this.canUndo?this.current.label:'';}
  get redoLabel(){return this.canRedo?this.entries[this.index+1].label:'';}
  get dirty(){return !!this.current && this.current.state!==this.saved?.state;}
  breakGroup(){this.group=null;this.groupTime=0;}
  push(project,label='修改答题卡',mergeKey=null){
    if(!this.current){this.reset(project,{saved:false});return true;}
    const entry={...this.encode(project),label};
    if(entry.state===this.current.state){this.collect();return false;}
    const now=this.clock();
    const merge=mergeKey && this.group===mergeKey && now-this.groupTime<1000 && !this.canRedo && this.current.state!==this.saved?.state;
    this.entries.splice(this.index+1);
    if(merge)this.entries[this.index]=entry;else {this.entries.push(entry);this.index++;}
    this.group=mergeKey;this.groupTime=now;this.prune();return true;
  }
  normalize(project){
    if(!this.current)return;
    const wasSaved=this.current.state===this.saved?.state;
    this.entries[this.index]={...this.encode(project),label:this.current.label};
    if(wasSaved)this.saved=this.current;
    this.prune();
  }
  capture(project){const value=this.encode(project);this.pending.add(value);return value;}
  releaseSnapshot(value){this.pending.delete(value);this.collect();}
  markSaved(snapshot=this.current){this.saved=snapshot;this.pending.delete(snapshot);this.breakGroup();this.collect();}
  undo(){if(!this.canUndo)return null;this.breakGroup();return this.decode(this.entries[--this.index]);}
  redo(){if(!this.canRedo)return null;this.breakGroup();return this.decode(this.entries[++this.index]);}
  collect(){
    const keep=new Set([...this.entries,this.saved,...this.pending].filter(Boolean).flatMap(e=>e.images));
    for(const [id,data] of this.images)if(!keep.has(id)){this.images.delete(id);this.byData.delete(data);}
  }
  bytes(){return [...this.entries,this.saved,...this.pending].filter(Boolean).reduce((sum,e)=>sum+e.state.length*2,0)+[...this.images.values()].reduce((sum,s)=>sum+s.length*2,0);}
  prune(){
    this.collect();
    while(this.entries.length>1 && (this.entries.length>this.limit+1 || this.bytes()>this.byteLimit)){
      if(this.index>0){this.entries.shift();this.index--;}else this.entries.pop();
      this.collect();
    }
  }
}
