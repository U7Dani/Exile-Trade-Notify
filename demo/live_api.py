"""Local-only experimental PoE1 bridge. GGG requests happen in the user's browser."""
import os,sys,secrets,hmac,json,hashlib,threading
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import datetime,timezone
from decimal import Decimal
from fastapi import FastAPI,Request,HTTPException
from fastapi.responses import FileResponse,JSONResponse
from pydantic import BaseModel,Field
import uvicorn
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
DIR=Path(os.environ.get('EXILE_LIVE_DATA',str(Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'ExileTradeNotify'/'live-api')))
DIR.mkdir(parents=True,exist_ok=True)
KEY=secrets.token_urlsafe(48)
os.environ.update(APP_TOKEN=KEY,DB_PATH=str(DIR/'live.sqlite'),FCM_ENABLED='false',SOURCE_APPROVED='false',AUTHORIZED_SOURCE_URL='')
import app as core
HOST='127.0.0.1:8768'
lock=threading.RLock()
class Listing(BaseModel):
    listing_id:str=Field(min_length=1,max_length=200)
    item_id:str=Field(min_length=1,max_length=200)
    name:str=Field(min_length=1,max_length=500)
    amount:Decimal=Field(gt=0,max_digits=30,decimal_places=10)
    currency:str=Field(min_length=1,max_length=80)
class Sync(BaseModel):
    account:str=Field(min_length=1,max_length=100)
    league:str=Field(min_length=1,max_length=100)
    history:list[core.Sale]|None=Field(default=None,max_length=1000)
    listing_ids:list[str]|None=Field(default=None,max_length=10000)
    listings:list[Listing]=Field(default_factory=list,max_length=1000)
    complete:bool=False
def scope(a,l):return hashlib.sha256(json.dumps([a.strip().casefold(),l.strip()]).encode()).hexdigest()
def now():return datetime.now(timezone.utc).isoformat()
@asynccontextmanager
async def lifespan(app):
    core.init()
    with core.db() as c:
        c.executescript("""CREATE TABLE IF NOT EXISTS scopes(scope TEXT PRIMARY KEY,account TEXT,league TEXT,last_sync TEXT);
        CREATE TABLE IF NOT EXISTS tracked(scope TEXT,listing_id TEXT,item_id TEXT,name TEXT,amount TEXT,currency TEXT,state TEXT,updated TEXT,first_seen TEXT,PRIMARY KEY(scope,listing_id));
        CREATE TABLE IF NOT EXISTS live_alerts(id TEXT PRIMARY KEY,scope TEXT,payload TEXT NOT NULL,notified INTEGER NOT NULL DEFAULT 0);
        """)
        if 'notified' not in {r['name'] for r in c.execute('PRAGMA table_info(live_alerts)')}:
            c.execute('ALTER TABLE live_alerts ADD COLUMN notified INTEGER NOT NULL DEFAULT 1')
        if 'first_seen' not in {r['name'] for r in c.execute('PRAGMA table_info(tracked)')}:
            c.execute('ALTER TABLE tracked ADD COLUMN first_seen TEXT')
            c.execute('UPDATE tracked SET first_seen=updated WHERE first_seen IS NULL')
        c.execute('INSERT OR IGNORE INTO devices VALUES(?,?,?)',('local-live-browser','','0'))
    yield
app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
@app.middleware('http')
async def guard(req:Request,call_next):
    if req.headers.get('host')!=HOST:return JSONResponse({'detail':'Local only'},403)
    r=await call_next(req)
    r.headers['Cache-Control']='no-store'
    r.headers['Referrer-Policy']='no-referrer'
    r.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
    return r
@app.get('/')
def home():return FileResponse(ROOT/'demo'/'live_api.html')
@app.get('/api/pair')
def pair():return {'key':KEY}
def authenticate(req):
    if not hmac.compare_digest(req.headers.get('authorization','').encode(),('Bearer '+KEY).encode()):raise HTTPException(401,'Invalid pairing')
@app.post('/api/check')
def check(req:Request):
    authenticate(req)
    return {'ok':True}
class Ack(BaseModel):
    sale_id:str=Field(min_length=1,max_length=200)
@app.post('/api/notification-ack')
def ack(a:Ack,req:Request):
    authenticate(req)
    with lock,core.db() as c:c.execute('UPDATE live_alerts SET notified=1 WHERE id=?',(a.sale_id,))
    return {'ok':True}
@app.post('/api/sync')
def sync(s:Sync,req:Request):
    authenticate(req)
    if s.history is None and s.listing_ids is None:raise HTTPException(422,'Missing snapshot')
    k=scope(s.account,s.league)
    result={'added':0,'queued':0,'baseline':False,'possible_gap':False}
    with lock:
        with core.db() as c:c.execute('INSERT INTO scopes VALUES(?,?,?,?) ON CONFLICT(scope) DO UPDATE SET last_sync=excluded.last_sync',(k,s.account,s.league,now()))
        if s.history is not None:
            result=core.ingest(core.Snapshot(league=k,result=s.history))
        with core.db() as c:
            if s.listing_ids is not None:
                ids=set(s.listing_ids)
                if any(not i or len(i)>200 for i in ids):raise HTTPException(422,'Invalid listing ID')
                if s.complete:
                    for row in c.execute('SELECT listing_id FROM tracked WHERE scope=? AND state=?',(k,'LISTED')).fetchall():
                        if row['listing_id'] not in ids:c.execute('UPDATE tracked SET state=?,updated=? WHERE scope=? AND listing_id=?',('PENDING',now(),k,row['listing_id']))
                for i in ids:
                    c.execute('INSERT INTO tracked VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(scope,listing_id) DO UPDATE SET state=CASE WHEN tracked.state=\'SOLD\' THEN tracked.state ELSE \'LISTED\' END,updated=excluded.updated',(k,i,'','Pending details','','','LISTED',now(),now()))
                for r in s.listings:
                    if r.listing_id not in ids:continue
                    c.execute('UPDATE tracked SET item_id=?,name=?,amount=?,currency=? WHERE scope=? AND listing_id=?',(r.item_id,r.name,str(r.amount),r.currency,k,r.listing_id))
            # Only exact item ID evidence; no disappearance alone is a sale.
            c.execute("UPDATE tracked SET state='SOLD',updated=? WHERE scope=? AND state='PENDING' AND item_id<>'' AND EXISTS (SELECT 1 FROM sales WHERE league=? AND sales.item_id=tracked.item_id AND sales.sold_at>=tracked.first_seen)",(now(),k,k))
        def record(r):
            payload={x:r[x] for x in ('sale_id','name','amount','currency','sold_at')}
            with core.db() as c:c.execute('INSERT OR IGNORE INTO live_alerts(id,scope,payload,notified) VALUES(?,?,?,0)',(r['sale_id'],r['league'],json.dumps(payload,ensure_ascii=False)))
        core.deliver_once(record)
        with core.db() as c:result['pending_notifications']=[json.loads(r[0]) for r in c.execute('SELECT payload FROM live_alerts WHERE scope=? AND notified=0 ORDER BY rowid LIMIT 100',(k,))]
    return result
@app.get('/api/state')
def state():
    with lock,core.db() as c:
        scopes=[dict(r) for r in c.execute('SELECT * FROM scopes ORDER BY last_sync DESC')]
        if not scopes:return {'scope':None,'sales':[],'alerts':[],'listings':[],'stats':{'count':0,'totals':{}}}
        k=scopes[0]['scope']
        alerts=[json.loads(r[0]) for r in c.execute('SELECT payload FROM live_alerts WHERE scope=? ORDER BY rowid DESC LIMIT 100',(k,))]
        tracked=[dict(r) for r in c.execute('SELECT listing_id,item_id,name,amount,currency,state,updated FROM tracked WHERE scope=? ORDER BY state,updated DESC LIMIT 500',(k,))]
        return {'scope':scopes[0],'sales':core.history(k,100,0),'alerts':alerts,'listings':tracked,'stats':core.stats(k)}
if __name__=='__main__':uvicorn.run(app,host='127.0.0.1',port=8768,access_log=False)
