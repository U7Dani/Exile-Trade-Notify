import os,sys,tempfile,secrets,uuid
from pathlib import Path
from datetime import datetime,timezone,timedelta
from contextlib import asynccontextmanager
from decimal import Decimal
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
os.environ.update(APP_TOKEN=secrets.token_urlsafe(40),DB_PATH=str(Path(tempfile.mkdtemp(prefix='exile-demo-'))/'demo.sqlite'),FCM_ENABLED='false',SOURCE_APPROVED='false',AUTHORIZED_SOURCE_URL='')
import app as core
from fastapi import FastAPI,Request,HTTPException
from fastapi.responses import FileResponse,JSONResponse
from pydantic import BaseModel,Field
import uvicorn
LEAGUE='Covens (demo)'
DEVICE='local-demo-device'
ITEMS=[('Headhunter','Leather Belt','45','divine'),('The Doctor','Divination Card','18','divine'),('Doom Heart','Onyx Amulet','12.5','divine'),('Storm Loop','Amethyst Ring','150','chaos'),('Mirror of Kalandra','Currency','1','mirror')]
alerts=[]
last=None
def sale(i,when=None):
    n,b,a,c=ITEMS[i]
    return dict(item_id=uuid.uuid4().hex,time=(when or datetime.now(timezone.utc)).isoformat(),price=dict(amount=a,currency=c),item=dict(name=n,typeLine=b))
def ingest(rows):
    return core.ingest(core.Snapshot.model_validate(dict(league=LEAGUE,result=rows)))
def reset():
    global last
    last=None
    alerts.clear()
    with core.db() as c:
        for t in ('sales','baselines','devices','outbox'): c.execute('DELETE FROM '+t)
        c.execute('INSERT INTO devices(token,currency,minimum) VALUES(?,?,?)',(DEVICE,'','0'))
    ingest([sale(i,datetime.now(timezone.utc)-timedelta(minutes=30*(i+1))) for i in range(4)])
@asynccontextmanager
async def lifespan(app):
    core.init()
    reset()
    yield
app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
@app.middleware('http')
async def guard(req:Request,call_next):
    if req.headers.get('host') not in ('127.0.0.1:8765','localhost:8765') or (req.method=='POST' and req.headers.get('x-exile-demo')!='1'):
        return JSONResponse({'error':'Local demo only'},403)
    r=await call_next(req)
    r.headers['Cache-Control']='no-store'
    return r
@app.get('/')
def home():return FileResponse(ROOT/'demo'/'index.html')
@app.get('/api/state')
def state():return dict(sales=core.history(LEAGUE,500,0),stats=core.stats(LEAGUE),alerts=alerts[-30:])
class Pref(BaseModel):
    currency:str=''
    minimum:Decimal=Field(default=Decimal(0),ge=0,le=1e12)
    enabled:bool=True
@app.post('/api/preferences')
def prefs(p:Pref):
    with core.db() as c:
        c.execute('DELETE FROM devices WHERE token=?',(DEVICE,))
        if p.enabled:c.execute('INSERT INTO devices(token,currency,minimum) VALUES(?,?,?)',(DEVICE,p.currency,str(p.minimum)))
    return {'ok':True}
class Sim(BaseModel):
    index:int=Field(ge=0,lt=len(ITEMS))
    duplicate:bool=False
@app.post('/api/simulate')
def simulate(s:Sim):
    global last
    if s.duplicate and last is None:raise HTTPException(400,'Simulate a sale first')
    last=last if s.duplicate else sale(s.index)
    result=ingest([last])
    sent=[]
    core.deliver_once(sent.append)
    for r in sent:alerts.append({k:r[k] for k in ('sale_id','name','amount','currency','sold_at','league')})
    return dict(result=result,alerts=alerts[-len(sent):] if sent else [])
@app.post('/api/reset')
def reset_api():
    reset()
    return {'ok':True}
if __name__=='__main__':uvicorn.run(app,host='127.0.0.1',port=8765,log_level='warning')
