import pytest
from fastapi.testclient import TestClient
import app as a

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(a,"DB",str(tmp_path/"test.sqlite"))
    monkeypatch.setattr(a,"TOKEN","x"*40)
    monkeypatch.setattr(a,"SOURCE_URL","")
    monkeypatch.setattr(a,"FIREBASE",False)
    with TestClient(a.app) as c:
        c.headers["Authorization"]="Bearer "+"x"*40
        yield c

def sale(i,amount=10,currency="divine"):
    return {"item_id":str(i),"time":"2026-12-06T22:00:00Z","price":{"amount":amount,"currency":currency},"item":{"name":"Headhunter","explicitMods":["test"]}}

def imp(c,rows,league="Test"):
    return c.post("/v1/import",json={"league":league,"result":rows})

def test_history_and_duplicates(client):
    assert imp(client,[sale(1)]).json()["baseline"]
    assert imp(client,[sale(1),sale(2,2)]).json()["added"]==1
    assert len(client.get("/v1/sales").json())==2
    assert client.get("/v1/stats").json()=={"count":2,"totals":{"divine":"12"}}
    assert imp(client,[sale(1)],"Other").json()["added"]==1

def test_push_filters_retry(client):
    client.post("/v1/devices",json={"token":"device-token-1","currency":"divine","minimum":5})
    assert imp(client,[sale(1)]).json()["queued"]==0
    assert imp(client,[sale(2,3),sale(3,6),sale(4,20,"chaos")]).json()["queued"]==1
    def fail(row): raise RuntimeError("offline")
    a.deliver_once(fail)
    with a.db() as c:
        assert c.execute("SELECT attempts FROM outbox").fetchone()[0]==1
        c.execute("UPDATE outbox SET next_at=0")
    sent=[]
    a.deliver_once(sent.append)
    assert len(sent)==1 and sent[0]["amount"]=="6"
    a.deliver_once(sent.append)
    assert len(sent)==1

def test_validation_and_auth(client):
    assert client.get("/v1/sales",headers={"Authorization":"Bearer bad"}).status_code==401
    assert imp(client,[sale(1,-1)]).status_code==422
    assert imp(client,[sale(1)]).status_code==200
    assert client.get("/v1/sales?league=Missing").json()==[]

def test_unregister(client):
    d={"token":"device-token-1"}
    assert client.post("/v1/devices",json=d).status_code==200
    imp(client,[])
    imp(client,[sale(1)])
    assert client.request("DELETE","/v1/devices",json=d).status_code==200
    sent=[]
    a.deliver_once(sent.append)
    assert not sent


def test_automatic_source_disabled_without_approval(monkeypatch):
    monkeypatch.setattr(a,"SOURCE_APPROVED",False)
    monkeypatch.setattr(a,"SOURCE_URL","https://example.com/sales")
    with pytest.raises(ValueError,match="approval"):
        a.fetch_source()
