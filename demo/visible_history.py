import json, os, re, threading, uuid
from datetime import datetime, timezone
from pathlib import Path
from decimal import Decimal
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
import uvicorn
from contextlib import asynccontextmanager
from faustus_watch import Watcher

ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get("LOCALAPPDATA",str(Path.home())))/"ExileTradeNotify"/"account-test"/"visible-history.json"
HOST="127.0.0.1:8767"
lock=threading.Lock()
watcher=Watcher(os.environ.get('EXILE_POE_LOG',''))
@asynccontextmanager
async def lifespan(app):
    watcher.start()
    yield
    watcher.stop()
app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
PATTERN=re.compile(r"^\s*Sold:\s*(.*?)\s+For:\s*([0-9]+(?:\.[0-9]+)?)\s*[x×]\s*(Divine Orb|Chaos Orb|Mirror of Kalandra|Exalted Orb)\b\s*(.*?)\s*$",re.I)
def parse(text):
    rows=[]
    for line in text.splitlines():
        if not line.strip():continue
        m=PATTERN.fullmatch(line)
        if not m:raise ValueError("Unrecognized row: "+line[:120])
        name,amount,currency,age=m.groups()
        if not name or Decimal(amount)<=0:raise ValueError("Invalid sale")
        rows.append(dict(name=name,amount=amount,currency=currency,age=age))
    if not rows or len(rows)>1000:raise ValueError("Expected 1–1000 sale rows")
    return rows
def key(r):
    return (" ".join(r["name"].casefold().replace("’","'").split()),Decimal(r["amount"]),r["currency"].casefold())
def compare(old,new):
    a,b=list(map(key,old)),list(map(key,new))
    if a==b:return 0,"unchanged"
    # A unique overlap of at least three consecutive rows is necessary.
    # Older tail rows may be omitted or newly displayed. Never infer from no overlap.
    candidates=[]
    for i in range(len(b)):
        n=min(len(a),len(b)-i)
        if n>=3 and b[i:i+n]==a[:n]:candidates.append(i)
    if len(candidates)!=1:return 0,"ambiguous"
    i=candidates[0]
    # Identical keys at the boundary can conceal a shifted repeated sale.
    if i and set(b[:i]) & set(a):return 0,"ambiguous"
    return i,"new" if i else "unchanged"
def read():
    return json.loads(DATA.read_text(encoding="utf-8"))
def save(d):
    DATA.parent.mkdir(parents=True,exist_ok=True)
    t=DATA.with_suffix(".tmp")
    t.write_text(json.dumps(d,ensure_ascii=False),encoding="utf-8")
    t.replace(DATA)
@app.middleware("http")
async def local(req:Request,call_next):
    if req.headers.get("host")!=HOST or (req.method=="POST" and (req.headers.get("x-exile-local")!="1" or req.headers.get("origin") not in (None,"http://"+HOST))):
        return JSONResponse({"detail":"Local only"},403)
    r=await call_next(req)
    r.headers["Cache-Control"]="no-store"
    r.headers["Content-Security-Policy"]="default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
    return r
@app.get("/")
def home():return FileResponse(ROOT/"visible_history.html")
@app.get("/api/live")
def live():return watcher.state()
@app.get("/api/state")
def state():
    with lock:return read()
class Snapshot(BaseModel):
    text:str=Field(min_length=1,max_length=200000)
    confirmed:bool=False
@app.post("/api/snapshot")
def snapshot(s:Snapshot):
    if not s.confirmed:raise HTTPException(422,"Confirm account and league first")
    try:rows=parse(s.text)
    except ValueError as e:raise HTTPException(422,str(e))
    with lock:
        d=read()
        n,status=compare(d["rows"],rows)
        if status=="ambiguous":return {"status":status,"new":[]}
        # Keep older rows when the newly observed list ends inside the old list.
        old=d["rows"]
        overlap=min(len(old),len(rows)-n)
        if overlap>=3 and list(map(key,rows[n:n+overlap]))==list(map(key,old[:overlap])):
            rows=rows+old[overlap:]
        detected=datetime.now(timezone.utc).isoformat()
        observed=[dict(r,notification_id=uuid.uuid4().hex,detected_at=detected) for r in rows[:n]]
        d["rows"]=rows
        d["source"]="Manual visible history"
        d["alerts"]=(observed+d.get("alerts",[]))[:100]
        save(d)
        return {"status":status,"new":observed}
if __name__=="__main__":uvicorn.run(app,host="127.0.0.1",port=8767,access_log=False)
