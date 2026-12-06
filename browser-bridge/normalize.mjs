const textKeys=["name","typeLine","baseType","icon","note"];
const listKeys=["implicitMods","explicitMods","fracturedMods","craftedMods","enchantMods"];
function safeItem(item){
  if(!item||typeof item!=="object"||Array.isArray(item))throw Error("Missing item");
  const out={};
  for(const key of textKeys)if(typeof item[key]==="string")out[key]=item[key].slice(0,2000);
  for(const key of ["ilvl","frameType","stackSize"])if(Number.isInteger(item[key]))out[key]=item[key];
  for(const key of listKeys)if(Array.isArray(item[key]))out[key]=item[key].filter(x=>typeof x==="string").slice(0,100).map(x=>x.slice(0,2000));
  if(!out.name&&!out.typeLine&&!out.baseType)throw Error("Missing item name");
  return out;
}
export function normalize(raw,league){
  league=league.trim();
  if(!league||league.length>100)throw Error("Select the exact PoE 1 league");
  const data=JSON.parse(raw);
  if(data.league&&data.league!==league)throw Error("League mismatch");
  if(data.game&&data.game!=="poe1")throw Error("Only PoE 1 is supported");
  const rows=Array.isArray(data)?data:data.result;
  if(!Array.isArray(rows)||rows.length>1000)throw Error("Expected result array (max 1000)");
  return {league,result:rows.map((r,i)=>{
    try{
      const item_id=r.item_id??r.item?.id;
      if(typeof item_id!=="string"||!item_id||item_id.length>200)throw Error("Missing stable item ID");
      if(typeof r.time!=="string"||!/(Z|[+-]\d\d:\d\d)$/i.test(r.time)||!Number.isFinite(Date.parse(r.time)))throw Error("Missing exact sale time with timezone");
      const amount=String(r.price?.amount??"");
      if(!/^\d{1,20}(\.\d{1,10})?$/.test(amount)||Number(amount)<=0)throw Error("Invalid price");
      const currency=r.price?.currency;
      if(typeof currency!=="string"||!currency||currency.length>80)throw Error("Missing currency");
      return {item_id,time:r.time,price:{amount,currency},item:safeItem(r.item)};
    }catch(e){throw Error("Row "+(i+1)+": "+e.message);}
  })};
}
export function target(value){
  const u=new URL(value.trim());
  if(u.protocol!=="https:"||u.username||u.password||u.search||u.hash)throw Error("HTTPS server URL required");
  if(/(^|\.)pathofexile\.com$/i.test(u.hostname))throw Error("Use your private Exile Trade Notify server, not GGG");
  return {origin:u.origin,endpoint:u.origin+u.pathname.replace(/\/+$/,"")+"/v1/import"};
}
