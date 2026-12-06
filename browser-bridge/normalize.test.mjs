import test from "node:test";
import assert from "node:assert/strict";
import {normalize,target} from "./normalize.mjs";
const row={item_id:"test",time:"2026-12-06T22:00:00Z",price:{amount:"45.5",currency:"divine"},item:{name:"Headhunter",explicitMods:["test"],account:"private",unknown:"ignore"}};
test("normalizes exact sale and strips unrelated private fields",()=>{const r=normalize(JSON.stringify({result:[row]}),"Covens");assert.equal(r.result[0].price.amount,"45.5");assert.equal(r.result[0].item.account,undefined);assert.equal(r.result[0].item.name,"Headhunter");});
test("rejects missing timezone and invalid price",()=>{assert.throws(()=>normalize(JSON.stringify([{...row,time:"2026-12-06T22:00:00"}]),"Covens"));assert.throws(()=>normalize(JSON.stringify([{...row,price:{amount:-1,currency:"divine"}}]),"Covens"));});
test("rejects other game, wrong league and ambiguous ID",()=>{assert.throws(()=>normalize(JSON.stringify({game:"poe2",result:[row]}),"Covens"));assert.throws(()=>normalize(JSON.stringify({league:"Standard",result:[row]}),"Covens"));assert.throws(()=>normalize(JSON.stringify([{...row,item_id:null}]),"Covens"));});
test("requires private HTTPS target",()=>{assert.equal(target("https://example.com/exile/").endpoint,"https://example.com/exile/v1/import");assert.throws(()=>target("http://example.com"));assert.throws(()=>target("https://www.pathofexile.com"));});
