(()=>{
if(!/^\/trade\/history\/?$/.test(location.pathname))return;
const C=globalThis.ExileConnector, PERIOD=300000;
const box=document.createElement("section");box.style.cssText="position:fixed;right:18px;top:100px;z-index:2147483647;width:330px;background:#1c1813;color:#f0dfc0;border:1px solid #ae8749;border-radius:10px;padding:14px;font:13px system-ui;box-shadow:0 6px 25px #0009";
box.innerHTML='<strong style="color:#e4bd7b">EXILE TRADE NOTIFY · PoE 1</strong><p>Solo historial de Faustus · 5 minutos. API web experimental, no respaldada oficialmente por GGG.</p><label>Cuenta <input data-id="account" placeholder="Account#1234"></label><br><label>Liga <input data-id="league" value="Covens"></label><br><button data-id="once">Sincronizar</button> <button data-id="start">Iniciar 5 min</button> <button data-id="stop">Detener</button><p data-id="status">En espera.</p><a href="http://127.0.0.1:8768/" target="_blank" rel="noopener noreferrer">Abrir panel local</a>';
document.body.append(box);const $=id=>box.querySelector('[data-id="'+id+'"]');for(const input of box.querySelectorAll("input:not([type=checkbox])"))input.style.cssText="width:95%;margin:4px 0;color:#fff;background:#30271b;border:1px solid #78613d";
let running=false,busy=false,timer=null,nextAllowed=0,controller=null;
function identify(){
 const match=document.body.innerText.match(/Logged in as\s+([^\s#]+#\d+)/i);
 if(match)$("account").value=match[1];
 for(const sel of document.querySelectorAll("select")){
   if(/league/i.test([sel.id,sel.name,sel.className,sel.parentElement?.className].join(" "))){
     const val=sel.selectedOptions?.[0]?.value||sel.selectedOptions?.[0]?.textContent;
     if(val){$("league").value=val.trim();break}
   }
 }
}
identify();
function status(s){$("status").textContent=s}
function stop(){running=false;clearTimeout(timer);controller?.abort();status("Detenido")}
function config(){const account=$("account").value.trim(),league=$("league").value.trim();if(!account||!league)throw Error("Introduce tu cuenta y liga");return {account,league}}
async function sync(){
 if(busy)return;busy=true;controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),30000);
 try{
 const cfg=config();
 const permit=await chrome.runtime.sendMessage({type:"reserve"});
 if(!permit?.ok){if(permit?.nextAllowed){nextAllowed=permit.nextAllowed;status("Próxima consulta permitida: "+new Date(nextAllowed).toLocaleTimeString());return}throw Error(permit?.error||"Vinculación no disponible")}
 nextAllowed=permit.nextAllowed;
 if(controller.signal.aborted)throw Error("Cancelado");
 status("Consultando historial...");
 const r=await fetch("/api/trade/history/"+encodeURIComponent(cfg.league),{method:"GET",credentials:"same-origin",redirect:"error",cache:"no-store",signal:controller.signal,headers:{Accept:"application/json"}});
 const delay=C.backoff(r.headers,r.status===429?PERIOD:0);
 if(delay>0){const limit=await chrome.runtime.sendMessage({type:"cooldown",until:Date.now()+delay});nextAllowed=Math.max(nextAllowed,limit?.nextAllowed||Date.now()+delay)}
 if(!r.ok)throw Error("GGG HTTP "+r.status+" · sincronización detenida");
 const history=C.sales(await r.json());
 const result=await chrome.runtime.sendMessage({type:"exile-sync",payload:{...cfg,history}});
 if(!result?.ok)throw Error(result?.error||"Error local");
 const d=result.data;status((d.baseline?"Historial inicial: ":"Nuevas ventas: ")+d.added+" · alertas: "+d.queued+(d.possible_gap?" · posible hueco de historial":"")+(result.notification_error?" · aviso de sistema pendiente":"")+" · próxima: "+new Date(Math.max(nextAllowed,Date.now())).toLocaleTimeString());
 }catch(e){running=false;clearTimeout(timer);status("Detenido: "+e.message)}
 finally{clearTimeout(timeout);busy=false;controller=null;if(running)timer=setTimeout(sync,Math.max(1000,nextAllowed-Date.now(),0))}
}
$("once").onclick=()=>{if(!running)sync()};$("start").onclick=()=>{if(running||busy)return;running=true;sync()};$("stop").onclick=stop;
window.addEventListener("pagehide",stop);for(const k of ["account","league"])$(k).addEventListener("change",()=>{if(running||busy)stop()});
})();