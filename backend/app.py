import os, sqlite3, json, hmac, hashlib, logging, threading, time
from datetime import datetime, timezone
from decimal import Decimal
from contextlib import asynccontextmanager, contextmanager
from urllib.parse import urlparse
import httpx
from fastapi import FastAPI, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, ValidationError, field_validator

log = logging.getLogger("exile")
DB = os.getenv("DB_PATH", "sales.sqlite")
TOKEN = os.getenv("APP_TOKEN", "")
SOURCE_URL = os.getenv("AUTHORIZED_SOURCE_URL", "")
SOURCE_LEAGUE = os.getenv("SOURCE_LEAGUE", "")
SOURCE_TOKEN = os.getenv("SOURCE_TOKEN", "")
SOURCE_APPROVED = os.getenv("SOURCE_APPROVED", "false").lower() == "true"
POLL_SECONDS = max(60, int(os.getenv("POLL_SECONDS", "300")))
FIREBASE = os.getenv("FCM_ENABLED", "false").lower() == "true"

@contextmanager
def db():
    conn = sqlite3.connect(DB, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()

def init():
    with db() as c:
        c.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS sales(id TEXT PRIMARY KEY, league TEXT NOT NULL, item_id TEXT NOT NULL, sold_at TEXT NOT NULL, name TEXT NOT NULL, amount TEXT NOT NULL, currency TEXT NOT NULL, item TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS baselines(league TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS devices(token TEXT PRIMARY KEY, currency TEXT NOT NULL DEFAULT '', minimum TEXT NOT NULL DEFAULT '0');
        CREATE TABLE IF NOT EXISTS outbox(sale_id TEXT NOT NULL, token TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, next_at REAL NOT NULL DEFAULT 0, PRIMARY KEY(sale_id, token));
        CREATE INDEX IF NOT EXISTS sales_time ON sales(league,sold_at DESC);
        """)

def auth(authorization: str = Header(default="")):
    if not TOKEN or not hmac.compare_digest(authorization.encode(), ("Bearer "+TOKEN).encode()):
        raise HTTPException(401, "Invalid access token")

class Price(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=30, decimal_places=10)
    currency: str = Field(min_length=1, max_length=80)

class Sale(BaseModel):
    item_id: str = Field(min_length=1, max_length=200)
    time: datetime
    price: Price
    item: dict

    @field_validator("time")
    @classmethod
    def utc(cls, value):
        if value.tzinfo is None:
            raise ValueError("Timezone required")
        return value.astimezone(timezone.utc)

class Snapshot(BaseModel):
    league: str = Field(min_length=1, max_length=100)
    result: list[Sale] = Field(max_length=1000)

class Device(BaseModel):
    token: str = Field(min_length=10,max_length=4096)
    currency: str = Field(default="",max_length=80)
    minimum: Decimal = Field(default=Decimal(0),ge=0,max_digits=30,decimal_places=10)

def ingest(snapshot):
    added = queued = 0
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        baseline = c.execute("SELECT 1 FROM baselines WHERE league=?", (snapshot.league,)).fetchone() is None
        previous = c.execute("SELECT count(*) FROM sales WHERE league=?", (snapshot.league,)).fetchone()[0]
        for s in snapshot.result:
            stamp = s.time.isoformat()
            sid = hashlib.sha256(json.dumps([snapshot.league,s.item_id,stamp],ensure_ascii=False).encode()).hexdigest()
            name = str(s.item.get("name") or s.item.get("typeLine") or s.item.get("baseType") or "Unknown item")[:300]
            row = c.execute("INSERT OR IGNORE INTO sales VALUES(?,?,?,?,?,?,?,?)",(sid,snapshot.league,s.item_id,stamp,name,str(s.price.amount),s.price.currency,json.dumps(s.item,ensure_ascii=False)))
            if not row.rowcount:
                continue
            added += 1
            if not baseline:
                for d in c.execute("SELECT * FROM devices").fetchall():
                    if (not d["currency"] or d["currency"] == s.price.currency) and s.price.amount >= Decimal(d["minimum"]):
                        c.execute("INSERT OR IGNORE INTO outbox(sale_id,token) VALUES(?,?)",(sid,d["token"]))
                        queued += 1
        c.execute("INSERT OR IGNORE INTO baselines VALUES(?)",(snapshot.league,))
    return {"added":added,"queued":queued,"baseline":baseline,"possible_gap":bool(previous and len(snapshot.result)>=100 and added==len(snapshot.result))}

def deliver_once(send):
    with db() as c:
        rows=c.execute("SELECT o.*,s.name,s.amount,s.currency,s.league,s.sold_at FROM outbox o JOIN sales s ON s.id=o.sale_id WHERE next_at<=? ORDER BY s.sold_at LIMIT 100",(time.time(),)).fetchall()
    for r in rows:
        try:
            send(dict(r))
        except Exception as e:
            log.warning("Push failed: %s",type(e).__name__)
            with db() as c:
                c.execute("UPDATE outbox SET attempts=attempts+1,next_at=? WHERE sale_id=? AND token=?",(time.time()+min(3600,30*2**min(r["attempts"],7)),r["sale_id"],r["token"]))
        else:
            with db() as c:
                c.execute("DELETE FROM outbox WHERE sale_id=? AND token=?",(r["sale_id"],r["token"]))

def firebase_send(row):
    import firebase_admin
    from firebase_admin import messaging
    if not firebase_admin._apps:
        firebase_admin.initialize_app()
    try:
        messaging.send(messaging.Message(
            token=row["token"],
            notification=messaging.Notification(title="Item sold: "+row["name"][:100],body=f'{row["amount"]} {row["currency"]} | {row["league"]} | {row["sold_at"][:19].replace("T", " ")} UTC'),
            data={"sale_id":row["sale_id"],"sold_at":row["sold_at"]},
            android=messaging.AndroidConfig(priority="high",notification=messaging.AndroidNotification(tag=row["sale_id"],channel_id="sales"))))
    except messaging.UnregisteredError:
        with db() as c:
            c.execute("DELETE FROM devices WHERE token=?",(row["token"],))
            c.execute("DELETE FROM outbox WHERE token=?",(row["token"],))

def fetch_source():
    if not SOURCE_APPROVED:
        raise ValueError("Source approval required")
    if urlparse(SOURCE_URL).scheme != "https" or not SOURCE_LEAGUE:
        raise ValueError("Authorized HTTPS source and league required")
    headers={"Accept":"application/json","User-Agent":"Exile-Trade-Notify/0.1"}
    if SOURCE_TOKEN:
        headers["Authorization"]="Bearer "+SOURCE_TOKEN
    with httpx.Client(timeout=20,follow_redirects=False) as client:
        response=client.get(SOURCE_URL,headers=headers)
        response.raise_for_status()
        data=response.json()
    return ingest(Snapshot.model_validate({"league":SOURCE_LEAGUE,"result":data["result"]}))

def worker(stop):
    next_poll=0
    while not stop.is_set():
        if SOURCE_URL and SOURCE_APPROVED and time.monotonic()>=next_poll:
            next_poll=time.monotonic()+POLL_SECONDS
            try:
                fetch_source()
            except httpx.HTTPStatusError as e:
                if e.response.status_code==429:
                    try:
                        delay=max(POLL_SECONDS,int(e.response.headers.get("Retry-After","300")))
                    except ValueError:
                        delay=max(POLL_SECONDS,300)
                    next_poll=time.monotonic()+delay
                elif e.response.status_code in (401,403):
                    next_poll=time.monotonic()+3600
                log.warning("Source HTTP status %s",e.response.status_code)
            except Exception as e:
                log.warning("Source unavailable: %s",type(e).__name__)
        if FIREBASE:
            try: deliver_once(firebase_send)
            except Exception as e: log.warning("Outbox unavailable: %s",type(e).__name__)
        stop.wait(10)

@asynccontextmanager
async def lifespan(app):
    if len(TOKEN)<32:
        raise RuntimeError("APP_TOKEN must contain at least 32 characters")
    init()
    stop=threading.Event()
    thread=threading.Thread(target=worker,args=(stop,),daemon=True)
    thread.start()
    yield
    stop.set()
    thread.join(timeout=25)

app=FastAPI(title="Exile Trade Notify",version="0.1.0",lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)

@app.get("/health")
def health():
    return {"ok":True}

@app.get("/v1/status",dependencies=[Depends(auth)])
def status():
    with db() as c:
        queued=c.execute("SELECT count(*) FROM outbox").fetchone()[0]
    return {"source_configured":bool(SOURCE_URL and SOURCE_APPROVED),"push_configured":FIREBASE,"pending_notifications":queued}

@app.post("/v1/import",dependencies=[Depends(auth)])
def import_sales(snapshot: Snapshot):
    return ingest(snapshot)

@app.post("/v1/devices",dependencies=[Depends(auth)])
def register(d: Device):
    with db() as c:
        c.execute("INSERT INTO devices VALUES(?,?,?) ON CONFLICT(token) DO UPDATE SET currency=excluded.currency,minimum=excluded.minimum",(d.token,d.currency,str(d.minimum)))
    return {"ok":True}

@app.delete("/v1/devices",dependencies=[Depends(auth)])
def unregister(d: Device):
    with db() as c:
        c.execute("DELETE FROM devices WHERE token=?",(d.token,))
        c.execute("DELETE FROM outbox WHERE token=?",(d.token,))
    return {"ok":True}

@app.get("/v1/sales",dependencies=[Depends(auth)])
def history(league: str="", limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0)):
    with db() as c:
        rows=c.execute("SELECT * FROM sales WHERE (?='' OR league=?) ORDER BY sold_at DESC,id DESC LIMIT ? OFFSET ?",(league,league,limit,offset)).fetchall()
    return [dict(r)|{"item":json.loads(r["item"])} for r in rows]

@app.get("/v1/stats",dependencies=[Depends(auth)])
def stats(league:str=""):
    totals={}
    with db() as c:
        rows=c.execute("SELECT amount,currency FROM sales WHERE (?='' OR league=?)",(league,league)).fetchall()
    for r in rows:
        totals[r["currency"]]=totals.get(r["currency"],Decimal(0))+Decimal(r["amount"])
    return {"count":len(rows),"totals":{k:str(v) for k,v in totals.items()}}
