const test=require("node:test"),assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs"),path=require("node:path");
test("shared five minute gate and notification acknowledgement",async()=>{
 let handler;const stored={pair:"test"},calls=[],alerts=[];
 const chrome={storage:{local:{setAccessLevel:async()=>{},get:async k=>({[k]:stored[k]}),set:async o=>Object.assign(stored,o),remove:async k=>delete stored[k]}},runtime:{id:"test",getURL:p=>"chrome-extension://test/"+p,onMessage:{addListener:fn=>handler=fn}},notifications:{create:async(id,o)=>{alerts.push(id);return id}}};
 const fetch=async(url,o)=>{calls.push(url);return {ok:true,json:async()=>url.endsWith("/api/pair")?{key:"a".repeat(48)}:url.endsWith("/api/sync")?{pending_notifications:[{sale_id:"id",name:"Belt",amount:"10",currency:"chaos",sold_at:"2026-12-01T10:00:00Z"}]}:{ok:true}}};
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,"background.js"),"utf8"),{chrome,fetch,URL,Date,Promise,Math,Number,AbortSignal,Error});
 const sender={id:"test",url:"https://www.pathofexile.com/trade/history",frameId:0};
 const send=m=>new Promise(resolve=>handler(m,sender,resolve));
 const r=await Promise.all([send({type:"reserve"}),send({type:"reserve"})]);
 assert.equal(r.filter(x=>x.ok).length,1);assert.ok(stored.nextAllowed-Date.now()>299000);
 const until=Date.now()+900000;await send({type:"cooldown",until});assert.equal(stored.nextAllowed,until);
 const s=await send({type:"exile-sync",payload:{history:[]}});assert.equal(s.ok,true);assert.equal(alerts[0],"sale-id");assert.ok(calls.some(x=>x.endsWith("/api/notification-ack")));
 const bad=await send({type:"exile-sync",payload:{history:[],listing_ids:[]}});assert.equal(bad.ok,false);
});
