"""Read-only PoE 1 Client.txt tailer. No API calls or game input."""
import hashlib, re, threading, time
from pathlib import Path
from collections import deque
from datetime import datetime

PATTERN=re.compile(r"^(?P<stamp>\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2})\s+.*?\[INFO Client \d+\]\s+Faustus:\s*(?P<message>.*?)\s*$")
MESSAGES={
    "You've had a sale, exile.":("sale","Faustus informa de una venta"),
    "Sold something while you were gone.":("offline","Faustus informa de ventas durante tu ausencia"),
    "We've made a trade.":("possible","Faustus informa de una operación comercial (tipo sin confirmar)"),
}
def parse(line):
    m=PATTERN.fullmatch(line.strip())
    if not m:return None
    msg=m["message"]
    if msg not in MESSAGES:return None
    kind,title=MESSAGES[msg]
    stamp=datetime.strptime(m["stamp"],"%Y/%m/%d %H:%M:%S").isoformat()
    return dict(id=hashlib.sha256(line.strip().encode()).hexdigest(),kind=kind,title=title,observed_at=stamp,message=msg,item=None,price=None)

class Watcher:
    def __init__(self,path):
        self.path=Path(path) if path else None
        self.stop_event=threading.Event()
        self.thread=None
        self.lock=threading.Lock()
        self.events=deque(maxlen=200)
        self.seen=deque(maxlen=1000)
        self.status="starting"
    def start(self):
        if self.thread and self.thread.is_alive():return
        self.stop_event.clear()
        self.thread=threading.Thread(target=self.run,daemon=True)
        self.thread.start()
    def stop(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=3)
    def state(self):
        with self.lock:
            return dict(status=self.status,path=str(self.path or ""),events=list(self.events))
    def record(self,line):
        e=parse(line)
        if e:
            with self.lock:
                if e["id"] in self.seen:return
                self.seen.append(e["id"])
                self.events.appendleft(e)
    def run(self):
        f=None; identity=None; partial=b""; initialized=False
        try:
            while not self.stop_event.is_set():
                try:
                    if not self.path:raise OSError("No log configured")
                    stat=self.path.stat()
                    current=(stat.st_dev,stat.st_ino)
                    if f is None or current!=identity or stat.st_size<f.tell():
                        if f:f.close()
                        f=self.path.open("rb")
                        identity=current
                        # First attachment ignores historic events. After a
                        # rotation/truncation, read the newly created file.
                        if not initialized:f.seek(0,2)
                        partial=b"";initialized=True
                    with self.lock:self.status="watching"
                    chunk=f.read(262144)
                    if chunk:
                        parts=(partial+chunk).split(b"\n")
                        partial=parts.pop()[-65536:]
                        for line in parts:self.record(line.decode("utf-8",errors="replace"))
                    else:self.stop_event.wait(.5)
                except OSError:
                    if f:f.close();f=None
                    with self.lock:self.status="waiting_for_log"
                    self.stop_event.wait(2)
        finally:
            if f:f.close()
            with self.lock:self.status="stopped"
