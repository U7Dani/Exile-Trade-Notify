import {normalize,target} from "./normalize.mjs";
const $=id=>document.getElementById(id);
let snapshot=null;
function invalidate(){$("send").disabled=true;snapshot=null;$("result").textContent="";}
$("raw").addEventListener("input",invalidate);
$("league").addEventListener("input",invalidate);
$("file").addEventListener("change",async()=>{
  invalidate();
  const file=$("file").files[0];
  if(!file)return;
  if(file.size>5_000_000){$("result").textContent="File too large";return;}
  $("raw").value=await file.text();
});
$("preview").addEventListener("click",()=>{
  invalidate();
  try{
    snapshot=normalize($("raw").value,$("league").value);
    $("result").textContent=snapshot.result.length+" validated sales in "+snapshot.league+"\n"+snapshot.result.slice(0,20).map(r=>(r.item.name||r.item.typeLine)+" | "+r.price.amount+" "+r.price.currency+" | "+r.time).join("\n");
    $("send").disabled=false;
  }catch(e){$("result").textContent=e.message;}
});
$("send").addEventListener("click",async()=>{
  $("send").disabled=true;
  let permission;
  try{
    if(!snapshot)throw Error("Validate first");
    const payload=JSON.stringify(snapshot);
    const dest=target($("server").value);
    const token=$("token").value.trim();
    if(token.length<32)throw Error("Invalid server token");
    permission={origins:[dest.origin+"/*"]};
    if(!await chrome.permissions.request(permission))throw Error("Server permission denied");
    const res=await fetch(dest.endpoint,{method:"POST",redirect:"error",credentials:"omit",headers:{"Authorization":"Bearer "+token,"Content-Type":"application/json"},body:payload,signal:AbortSignal.timeout(20000)});
    if(!res.ok)throw Error("Server HTTP "+res.status);
    const info=await res.json();
    $("result").textContent="Imported "+info.added+" new sales; "+info.queued+" notifications queued. "+(info.baseline?"First snapshot: no alerts.":"")+(info.possible_gap?" Possible history gap.":"");
    $("token").value="";
  }catch(e){$("result").textContent=e.message;}
  finally{if(permission)await chrome.permissions.remove(permission);$("send").disabled=!snapshot;}
});
