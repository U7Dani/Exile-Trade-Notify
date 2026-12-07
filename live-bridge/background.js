chrome.storage.local.setAccessLevel({accessLevel:"TRUSTED_CONTEXTS"}).catch(()=>{});
const PERIOD=300000, BASE="http://127.0.0.1:8768";let queue=Promise.resolve();
function serialized(fn){const p=queue.then(fn);queue=p.catch(()=>{});return p}
async function local(path,pair,payload){const r=await fetch(BASE+path,{method:"POST",redirect:"error",credentials:"omit",headers:{"Content-Type":"application/json","Authorization":"Bearer "+pair},body:JSON.stringify(payload),signal:AbortSignal.timeout(20000)});if(!r.ok)throw Error("Servidor local HTTP "+r.status);return r.json()}
async function autoPair(){
 const r=await fetch(BASE+"/api/pair",{credentials:"omit",cache:"no-store",redirect:"error",signal:AbortSignal.timeout(5000)});
 if(!r.ok)throw Error("Servidor local no disponible");
 const {key}=await r.json();if(typeof key!=="string"||key.length<32)throw Error("Respuesta local inv?lida");
 return key;
}
async function notify(a){await chrome.notifications.create("sale-"+a.sale_id,{type:"basic",iconUrl:"icon128.png",title:"Objeto vendido: "+a.name.slice(0,100),message:a.amount+" "+a.currency+" · "+new Date(a.sold_at).toLocaleString(),priority:2})}
chrome.runtime.onMessage.addListener((m,s,reply)=>{
 const popup=s.id===chrome.runtime.id&&s.url===chrome.runtime.getURL("popup.html");
 let history=false;try{const u=new URL(s.url);history=s.id===chrome.runtime.id&&u.origin==="https://www.pathofexile.com"&&/^\/trade\/history\/?$/.test(u.pathname)&&s.frameId===0}catch(e){}
 if(!popup&&!history){reply({ok:false,error:"Invalid sender"});return false}
 (async()=>{try{
 if(popup&&["pair","unpair","test","connect"].includes(m?.type)){
  if(m.type==="pair"){if(typeof m.key!=="string"||m.key.length<32)throw Error("Invalid key");await local("/api/check",m.key,{});await chrome.storage.local.set({pair:m.key})}
  else if(m.type==="connect"){await local("/api/check",await autoPair(),{})}
  else if(m.type==="unpair")await chrome.storage.local.remove("pair");
  else await chrome.notifications.create("exile-test",{type:"basic",iconUrl:"icon128.png",title:"Exile Trade Notify · PRUEBA",message:"Aviso simulado; no representa una venta real."});
  return reply({ok:true});
 }
 if(!history)throw Error("Invalid action");
 const {pair}=await chrome.storage.local.get("pair");if(!pair)throw Error("Vincula la extensión primero");
 if(m.type==="reserve"){await local("/api/check",pair,{});return reply(await serialized(async()=>{let {nextAllowed=0}=await chrome.storage.local.get("nextAllowed");if(Date.now()<nextAllowed)return {ok:false,nextAllowed};nextAllowed=Date.now()+PERIOD;await chrome.storage.local.set({nextAllowed});return {ok:true,nextAllowed}}))}
 if(m.type==="cooldown"){return reply(await serialized(async()=>{let {nextAllowed=0}=await chrome.storage.local.get("nextAllowed");if(Number.isFinite(m.until))nextAllowed=Math.max(nextAllowed,m.until);await chrome.storage.local.set({nextAllowed});return {ok:true,nextAllowed}}))}
 if(m.type==="exile-sync"){if(!Array.isArray(m.payload?.history)||m.payload.listing_ids!==undefined)throw Error("History only");const d=await local("/api/sync",pair,m.payload);let notification_error=false;for(const a of d.pending_notifications||[]){try{await notify(a);await local("/api/notification-ack",pair,{sale_id:a.sale_id})}catch(e){notification_error=true;break}}return reply({ok:true,data:d,notification_error})}
 throw Error("Invalid action");
 }catch(e){reply({ok:false,error:e.message})}})();return true;
});