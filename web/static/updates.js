import {apiUrl} from "./api-path.js";
// No service worker, forced reload, or polling of the rendering API.
export function watchWebUpdates(onUpdate, fetcher=fetch) {
  const current=new URL(import.meta.url).pathname.match(/\/assets\/([a-f0-9]{24})\//)?.[1];
  if(!current || window.__PAPER_DESKTOP__)return;
  let last=0, checking=false;
  async function check() {
    if(checking || Date.now()-last<6*3600*1000)return;
    checking=true;last=Date.now();
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),5000);
    try {
      const response=await fetcher(apiUrl('/version.json'),{cache:'no-cache',signal:controller.signal});
      if(!response.ok)return;
      const info=await response.json();
      if(info.api_protocol===1 && /^[a-f0-9]{24}$/.test(info.bundle) && info.bundle!==current)onUpdate(info);
    } catch {} finally {clearTimeout(timer);checking=false;}
  }
  setTimeout(check,15000);
  document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')check();});
  setInterval(()=>{if(document.visibilityState==='visible')check();},6*3600*1000);
}
