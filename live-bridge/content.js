(()=>{
if(location.pathname!=="/trade/history"&&location.pathname!=="/trade/history/")return;
const C=globalThis.ExileConnector;
const box=document.createElement("section");box.style.cssText="position:fixed;right:18px;top:100px;z-index:2147483647;width:330px;background:#1c1813;color:#f0dfc0;border:1px solid #ae8749;border-radius:10px;padding:14px;font:13px system-ui;box-shadow:0 6px 25px #0009";
box.innerHTML='<strong style="color:#e4bd7b">EXILE TRADE NOTIFY · PoE 1</strong><p>Experimental: web endpoints unsupported by GGG. Terms risk; opt in only if you accept it. No session cookie is read or copied.</p><label>Account <input data-id="account" placeholder="Account#1234"></label><br><label>League <input data-id="league" value="Covens"></label><br><label><input data-id="search" type="checkbox"> Also track listings (experimental)</label><br><label><input data-id="consent" type="checkbox"> I accept the API/terms risk.</label><br><button data-id="once">Sync once</button> <button data-id="start">Start 5 min</button> <button data-id="stop">Stop</button><p data-id="status">Idle</p><a href="http://127.0.0.1:8768/" target="_blank" rel="noopener noreferrer">Open local dashboard</a>';
document.body.append(box);const $=id=>box.querySelector('[data-id="'+id+'"]');for(const input of box.querySelectorAll("input:not([type=checkbox])"))input.style.cssText="width:95%;margin:4px 0;color:#fff;background:#30271b;border:1px solid #78613d";
let running=false,busy=false,timer=null,nextAllowed=0,searchAt=0,controller=null;
function status(s){$("status").textContent=s}
function stop(){running=false;clearTimeout(timer);if(controller)controller.abort();status("Stopped")}
async function request(path,options={}){
 if(!path.startsWith("/api/trade/"))throw Error("Invalid endpoint");
 const r=await fetch(path,{...options,credentials:"same-origin",redirect:"error",cache:"no-store",signal:controller.signal,headers:{Accept:"application/json",...(options.headers||{})}});
 const wait=C.backoff(r.headers,0);nextAllowed=Math.max(nextAllowed,Date.now()+wait);
 if(r.status===429){nextAllowed=Math.max(nextAllowed,Date.now()+300000);throw Error("Rate limited; stopped. Respect Retry-After.")}
 if(!r.ok)throw Error("GGG HTTP "+r.status+"; stopped");
 const d=await r.json();if(d?.error)throw Error("GGG API error; stopped");return d;
}
function config(){const account=$("account").value.trim(),league=$("league").value.trim();if(!$("consent").checked)throw Error("Explicit risk opt-in required");if(!account||!league)throw Error("Enter account and league");return {account,league,search:$("search").checked}}
async function sync(){
 if(busy)return;busy=true;controller=new AbortController();let timeout=setTimeout(()=>controller.abort(),30000);
 try{
 const cfg=config();if(Date.now()<nextAllowed)throw Error("Rate-limit cooldown active; retry later");
 status("Reading merchant history...");
 const history=C.sales(await request("/api/trade/history/"+encodeURIComponent(cfg.league)));
 let payload={account:cfg.account,league:cfg.league,history};
 // Record confirmed history even if the optional listing endpoint fails later.
 let r=await chrome.runtime.sendMessage({type:"exile-sync",payload});if(!r?.ok)throw Error(r?.error||"Local bridge failed");
 const result=r.data;status("History: "+result.added+" new records; "+result.queued+" alerts");
 if(cfg.search&&Date.now()>=searchAt&&Date.now()>=nextAllowed){
   searchAt=Date.now()+900000;
   const q=await request("/api/trade/search/"+encodeURIComponent(cfg.league),{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(C.searchBody(cfg.account))});
   if(!Array.isArray(q.result)||!Number.isInteger(q.total)||typeof q.id!=="string")throw Error("Unexpected search response");
   const ids=q.result.filter(x=>typeof x==="string"&&/^[a-zA-Z0-9_-]+$/.test(x));
   let detail=[];
   // Limit to one fetch of 10 details per 15 min cycle; never treat truncated search as full.
   if(ids.length&&Date.now()>=nextAllowed)detail=C.listings(await request("/api/trade/fetch/"+ids.slice(0,10).join(",")+"?query="+encodeURIComponent(q.id)),cfg.account);
   r=await chrome.runtime.sendMessage({type:"exile-sync",payload:{account:cfg.account,league:cfg.league,listing_ids:ids,listings:detail,complete:!q.inexact&&q.total===ids.length}});
   if(!r?.ok)throw Error(r?.error||"Local bridge failed");status("History: "+result.added+" new; listings "+q.total+" ("+detail.length+" detailed)");
 }
 }catch(e){running=false;clearTimeout(timer);status("Stopped: "+e.message)}
 finally{clearTimeout(timeout);busy=false;controller=null;if(running)timer=setTimeout(sync,Math.max(300000,nextAllowed-Date.now()))}
}
$("once").onclick=()=>{if(!running)sync()};$("start").onclick=()=>{if(running||busy)return;running=true;sync()};$("stop").onclick=stop;
window.addEventListener("pagehide",stop);for(const k of ["account","league","search","consent"])$(k).addEventListener("change",()=>{if(running||busy)stop()});
})();