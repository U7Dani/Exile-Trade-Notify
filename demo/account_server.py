"""Local-only PoE 1 account history test. No GGG credentials or automated requests."""
import os, sys, secrets, hashlib, json, threading
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, ValidationError
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
data_dir = Path(os.environ.get('EXILE_LOCAL_DATA', str(Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'ExileTradeNotify' / 'account-test')))
data_dir.mkdir(parents=True, exist_ok=True)
os.environ.update(APP_TOKEN=secrets.token_urlsafe(40), DB_PATH=str(data_dir/'history.sqlite'), FCM_ENABLED='false', SOURCE_APPROVED='false', AUTHORIZED_SOURCE_URL='')
import app as core
PORT=int(os.getenv('EXILE_LOCAL_PORT','8766'))
HOST=f'127.0.0.1:{PORT}'
lock=threading.RLock()
SAFE_TEXT=('name','typeLine','baseType','note')
SAFE_LIST=('implicitMods','explicitMods','fracturedMods','craftedMods','enchantMods','utilityMods')
class Account(BaseModel):
    account:str=Field(min_length=1,max_length=100)
    league:str=Field(min_length=1,max_length=100)
class Import(Account):
    payload:dict | list
    confirmed:bool=False
class Pref(Account):
    enabled:bool=True
    currency:str=Field(default='',max_length=80)
    minimum:Decimal=Field(default=Decimal(0),ge=0,max_digits=30,decimal_places=10)

def scope(a):
    if not a.account.strip() or not a.league.strip():raise HTTPException(422,'Cuenta y liga obligatorias')
    return 'local:'+hashlib.sha256(json.dumps([a.account.strip().casefold(),a.league.strip()],ensure_ascii=False).encode()).hexdigest()

def normalize(a):
    p=a.payload
    if isinstance(p,dict):
        if p.get('game') not in (None,'poe1'):raise HTTPException(422,'Solo PoE 1')
        if p.get('league') not in (None,a.league.strip()):raise HTTPException(422,'La liga no coincide')
        rows=p.get('result')
    else:rows=p
    if not isinstance(rows,list) or len(rows)>1000:raise HTTPException(422,'Se esperaba result[] (máximo 1000)')
    normalized=[]
    for i,r in enumerate(rows):
        if not isinstance(r,dict) or not isinstance(r.get('item'),dict):raise HTTPException(422,f'Fila {i+1}: objeto inválido')
        item=r['item']
        clean={k:item[k][:2000] for k in SAFE_TEXT if isinstance(item.get(k),str)}
        clean.update({k:item[k] for k in ('ilvl','frameType','stackSize') if isinstance(item.get(k),int)})
        clean.update({k:[v[:2000] for v in item[k][:100] if isinstance(v,str)] for k in SAFE_LIST if isinstance(item.get(k),list)})
        if not any(clean.get(k) for k in ('name','typeLine','baseType')):raise HTTPException(422,f'Fila {i+1}: nombre ausente')
        try:
            normalized.append(core.Sale.model_validate(dict(item_id=r.get('item_id') or item.get('id'),time=r.get('time'),price=r.get('price'),item=clean)))
        except ValidationError:raise HTTPException(422,f'Fila {i+1}: falta ID, fecha con zona horaria o precio válido')
    return core.Snapshot(league=scope(a),result=normalized)

@asynccontextmanager
async def lifespan(app):
    core.init()
    with core.db() as c:
        c.executescript('CREATE TABLE IF NOT EXISTS local_prefs(scope TEXT PRIMARY KEY, enabled INTEGER, currency TEXT, minimum TEXT); CREATE TABLE IF NOT EXISTS local_alerts(id TEXT PRIMARY KEY, scope TEXT NOT NULL, payload TEXT NOT NULL);')
    yield

app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
@app.middleware('http')
async def guard(req:Request,call_next):
    if req.headers.get('host')!=HOST or (req.method=='POST' and (req.headers.get('x-exile-local')!='1' or req.headers.get('origin') not in (None,'http://'+HOST))):
        return JSONResponse({'detail':'Local only'},403)
    r=await call_next(req)
    r.headers['Cache-Control']='no-store'
    r.headers['Referrer-Policy']='no-referrer'
    r.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
    return r
@app.get('/')
def home():return FileResponse(ROOT/'demo'/'account.html')
@app.get('/api/state')
def state(account:str,league:str):
    a=Account(account=account,league=league)
    key=scope(a)
    with lock,core.db() as c:
        p=c.execute('SELECT enabled,currency,minimum FROM local_prefs WHERE scope=?',(key,)).fetchone()
        baseline=c.execute('SELECT 1 FROM baselines WHERE league=?',(key,)).fetchone() is not None
        alerts=[json.loads(r[0]) for r in c.execute('SELECT payload FROM local_alerts WHERE scope=? ORDER BY rowid DESC LIMIT 50',(key,))]
    sales=core.history(key,500,0)
    return dict(imported=baseline,sales=[{k:v for k,v in r.items() if k!='league'} for r in sales],stats=core.stats(key),alerts=alerts,prefs=dict(p) if p else dict(enabled=True,currency='',minimum='0'))
@app.post('/api/preview')
def preview(a:Import):
    s=normalize(a)
    return dict(count=len(s.result),items=[dict(name=r.item.get('name') or r.item.get('typeLine') or r.item.get('baseType'),amount=str(r.price.amount),currency=r.price.currency,time=r.time.isoformat()) for r in s.result[:8]])
@app.post('/api/prefs')
def prefs(a:Pref):
    with lock,core.db() as c:c.execute('INSERT OR REPLACE INTO local_prefs VALUES(?,?,?,?)',(scope(a),int(a.enabled),a.currency,str(a.minimum)))
    return {'ok':True}
@app.post('/api/import')
def ingest(a:Import):
    if not a.confirmed:raise HTTPException(422,'Confirma que son tus ventas de Faustus')
    s=normalize(a)
    key=s.league
    with lock:
        with core.db() as c:
            p=c.execute('SELECT enabled,currency,minimum FROM local_prefs WHERE scope=?',(key,)).fetchone()
            c.execute('DELETE FROM devices')
            if not p or p['enabled']:c.execute('INSERT INTO devices VALUES(?,?,?)',('local-account-test-device',p['currency'] if p else '',p['minimum'] if p else '0'))
        result=core.ingest(s)
        sent=[]
        def record(r):
            payload={k:r[k] for k in ('sale_id','name','amount','currency','sold_at')}
            with core.db() as c:c.execute('INSERT OR IGNORE INTO local_alerts VALUES(?,?,?)',(r['sale_id'],r['league'],json.dumps(payload,ensure_ascii=False)))
            if r['league']==key:sent.append(payload)
        # Drain the local outbox in batches, never contact Firebase.
        while True:
            with core.db() as c: pending=c.execute('SELECT count(*) FROM outbox WHERE next_at<=?',(__import__('time').time(),)).fetchone()[0]
            if not pending:break
            core.deliver_once(record)
            with core.db() as c: after=c.execute('SELECT count(*) FROM outbox WHERE next_at<=?',(__import__('time').time(),)).fetchone()[0]
            if after>=pending:break
    return dict(result=result,alerts=sent)
if __name__=='__main__':uvicorn.run(app,host='127.0.0.1',port=PORT,log_level='warning',access_log=False)
