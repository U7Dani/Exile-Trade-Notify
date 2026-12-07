import os,tempfile,unittest
from datetime import datetime,timezone,timedelta
os.environ["EXILE_LIVE_DATA"]=tempfile.mkdtemp(prefix="exile-live-fixture-")
from fastapi.testclient import TestClient
import live_api as a
class TestLive(unittest.TestCase):
 def test_sync(self):
  with TestClient(a.app,base_url="http://"+a.HOST) as c:
   headers={"Authorization":"Bearer "+a.KEY}
   def sync(**kwargs):
    r=c.post("/api/sync",headers=headers,json={"account":"Fixture#1234","league":"Test","**ignored":0,**kwargs})
    self.assertEqual(r.status_code,200,r.text);return r.json()
   def sale(i):
    return {"item_id":i,"time":(datetime.now(timezone.utc)+timedelta(seconds=5)).isoformat(),"price":{"amount":10,"currency":"chaos"},"item":{"name":"Fixture Belt"}}
   self.assertTrue(sync(history=[sale("old")])["baseline"])
   sync(listing_ids=["listing1"],listings=[{"listing_id":"listing1","item_id":"i1","name":"Fixture Belt","amount":10,"currency":"chaos"}],complete=True)
   sync(listing_ids=[],complete=False)
   self.assertEqual(c.get("/api/state").json()["listings"][0]["state"],"LISTED")
   sync(listing_ids=[],complete=True)
   self.assertEqual(c.get("/api/state").json()["listings"][0]["state"],"PENDING")
   self.assertEqual(c.get("/api/state").json()["alerts"],[])
   v=sale("i1")
   r=sync(history=[v]);self.assertEqual(r["queued"],1);self.assertEqual(len(r["pending_notifications"]),1)
   d=c.get("/api/state").json()
   self.assertEqual(d["listings"][0]["state"],"SOLD");self.assertEqual(len(d["alerts"]),1)
   r=sync(history=[v]);self.assertEqual(r["added"],0);self.assertEqual(len(r["pending_notifications"]),1)
   self.assertEqual(c.post("/api/notification-ack",headers=headers,json={"sale_id":r["pending_notifications"][0]["sale_id"]}).status_code,200)
   self.assertEqual(sync(history=[v])["pending_notifications"],[])
   self.assertEqual(c.post("/api/sync",json={"account":"a","league":"b","history":[]}).status_code,401)
if __name__=="__main__":unittest.main()
