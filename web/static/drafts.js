// Local recovery only: browser IndexedDB or the authenticated native loopback service.
import {apiUrl} from "./api-path.js";

function documentId() {
  if(crypto.randomUUID)return crypto.randomUUID();
  const b=crypto.getRandomValues(new Uint8Array(16));b[6]=(b[6]&15)|64;b[8]=(b[8]&63)|128;
  const h=Array.from(b,x=>x.toString(16).padStart(2,"0")).join("");
  return `${h.slice(0,8)}-${h.slice(8,12)}-${h.slice(12,16)}-${h.slice(16,20)}-${h.slice(20)}`;
}
export class DraftWriter {
  constructor(store, status=()=>{}, delay=650) {
    this.store=store; this.status=status; this.delay=delay;
    this.id=documentId(); this.sequence=0; this.saved=0; this.pending=null; this.running=null;
  }
  async newDocument() {
    await this.flush(); this.id=documentId(); this.sequence=0; this.saved=0; this.pending=null;
  }
  changed(project) {
    this.pending={format:1,id:this.id,sequence:++this.sequence,updated:Date.now(),
      title:project.course_name || "未命名答题卡",project:structuredClone(project)};
    this.status("pending"); clearTimeout(this.timer);
    this.timer=setTimeout(()=>this.flush().catch(()=>{}),this.delay);
  }
  async flush() {
    clearTimeout(this.timer);
    if(this.running) { await this.running; if(this.saved<this.sequence) return this.flush(); return; }
    this.running=(async()=>{
      while(this.pending && this.saved<this.sequence) {
        const record=this.pending;
        try { await this.store.save(record); this.saved=record.sequence; }
        catch(error) { this.status("error",error); throw error; }
      }
      if(this.pending)this.status("saved",this.pending.updated);
    })();
    try { await this.running; } finally {this.running=null;}
  }
}

export function browserStore(indexed=indexedDB) {
  let opened;
  function db() {
    if(!opened)opened=new Promise((resolve,reject)=>{
      const r=indexed.open("papercraft-local-drafts",1);
      r.onupgradeneeded=()=>r.result.createObjectStore("drafts",{keyPath:"id"});
      r.onsuccess=()=>{r.result.onversionchange=()=>r.result.close();resolve(r.result);};
      r.onerror=()=>reject(r.error); r.onblocked=()=>reject(new Error("请关闭其他旧版标签页后重试"));
    });
    return opened;
  }
  async function transaction(mode, action) {
    const database=await db();
    return new Promise((resolve,reject)=>{
      const t=database.transaction("drafts",mode), store=t.objectStore("drafts");
      let result;
      action(store,value=>{result=value;});
      t.oncomplete=()=>resolve(result); t.onerror=()=>reject(t.error); t.onabort=()=>reject(t.error || new Error("草稿保存中断"));
    });
  }
  return {
    list:()=>transaction("readonly",(s,done)=>{
      const records=[];s.openCursor().onsuccess=e=>{
        const cursor=e.target.result;
        if(!cursor){done(records.sort((a,b)=>b.updated-a.updated));return;}
        const {id,sequence,updated,title,format}=cursor.value;
        records.push({id,sequence,updated,title,format});cursor.continue();
      };
    }),
    read:id=>transaction("readonly",(s,done)=>{s.get(id).onsuccess=e=>done(e.target.result);}),
    save:record=>transaction("readwrite",s=>{s.get(record.id).onsuccess=e=>{
      const old=e.target.result;
      if(!old || old.sequence<record.sequence)s.put({...record,previous:old?{...old,previous:undefined}:null});
    };}),
  };
}

export function nativeStore() {
  async function request(path,body) {
    const controller=new AbortController(), timer=setTimeout(()=>controller.abort(),10000);
    try {
      const r=await fetch(apiUrl(path),{signal:controller.signal,...(body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{})});
      const data=await r.json();if(!r.ok)throw new Error(data.error || "本机草稿保存失败");return data;
    } finally {clearTimeout(timer);}
  }
  return {list:async()=>(await request("/api/local/drafts")).drafts,
    read:id=>request("/api/local/drafts/"+encodeURIComponent(id)),save:record=>request("/api/local/drafts",record)};
}
