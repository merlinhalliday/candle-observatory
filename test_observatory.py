import pytest

import app
import collect
import store


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(store,"DB",tmp_path/"study.sqlite")
    app.rankings.cache_clear()
    db = store.connect()
    yield db
    db.close()


def fill(t, side, price, size=1):
    return dict(transaction_hash="0x0123",side="BUY",timestamp=t, outcome=side, price=price, size=size, proxy_wallet="Example")


def test_earliest_buy_weighted_and_two_sided():
    rows = [fill(400,"Down",.4),fill(310,"Up",.4),fill(310,"Up",.8,3)]
    account, seconds, side, price, both = next(collect.first_entries(rows,300))
    assert len(account)==16 and "Example" not in account
    assert (seconds,side,both)==(10,"Up",1)
    assert price == pytest.approx(.7)
    assert list(collect.first_entries(rows+[fill(310,"Down",.6)],300)) == []


def test_full_history_and_cursor(monkeypatch):
    def page(session,url,**params):
        times = [600,599] if "cursor" not in params else [300,299]
        rows = [dict(timestamp=t,condition_id="abc",side="BUY") for t in times]
        rows.append(dict(timestamp=310,condition_id="abc",side="SELL"))
        return {"data":rows, "pagination":{"next_cursor":None if "cursor" in params else "two"}}
    monkeypatch.setattr(collect,"fetch",page)
    assert [r["timestamp"] for r in collect.activity(None,"abc")] == [600,599,310,300,299,310]


def test_settlement_once(db,monkeypatch):
    monkeypatch.setattr(collect,"outcome",lambda *a:None)
    collect.save_market(None,db,"ETH",300)
    assert not db.execute("SELECT * FROM markets").fetchall()
    monkeypatch.setattr(collect,"outcome",lambda *a:("abc",{"Up":"a","Down":"b"},"Up",("chainlink",20,21)))
    monkeypatch.setattr(collect,"minute_prices",lambda *a:{300:.5})
    monkeypatch.setattr(collect,"activity",lambda *a:[fill(350,"Up",.8)])
    for _ in range(2):
        collect.save_market(None,db,"ETH",300)
    assert db.execute("SELECT count(*) FROM entries").fetchone()==(1,)
    assert db.execute("SELECT count(*),count(up) FROM prices").fetchone()==(5,1)


def test_cohort_and_filter(db):
    start = 1797344700
    a,b = "a"*16,"b"*16
    with db:
        for i in range(288):
            t=start+i*300
            db.execute("INSERT INTO markets VALUES ('ETH',?,'Up',?)",(t,t+600))
            if i < 25:
                db.execute("INSERT INTO entries VALUES ('ETH',?,?,1,'Up',.8,1)",(t,a))
            if i >= 144:
                db.execute("INSERT INTO entries VALUES ('ETH',?,?,1,'Up',.1,0)",(t,b))
    client=app.server.test_client()
    url="/observatory/board?symbol=ETH&example=1"
    assert client.get(url).json["rows"][0]["account"]==b
    study=client.get(url+"&order=early").json
    assert (study["markets"],study["observed"]) == (288,169)
    assert study["total"]==1 and study["rows"][0]["account"]==a
    assert study["early"]==pytest.approx(5) and study["late"]==0
    assert client.get(url+"&order=early&single=1").json["total"]==0
    assert client.get("/observatory/board?hours=999").status_code==400
    assert client.get("/observatory/").status_code==200


def test_price_ticks(monkeypatch):
    ticks=[dict(timestamp=300,resolution_seconds=60,price=.6),
           dict(timestamp=301,resolution_seconds=0,price=1)]
    monkeypatch.setattr(collect,"fetch",lambda *a,**k:{"data":ticks})
    assert collect.minute_prices(None,"token",300)=={300:.6}

def test_dashboard_between_imports(db):
    # The web service mounts the database directory read-only.
    assert db.execute("PRAGMA journal_mode").fetchone() == ("delete",)
    with db:
        db.execute("INSERT INTO markets VALUES ('BTC',300,'Up',900)")
    db.close()
    reader = store.connect(readonly=True)
    assert reader.execute("SELECT winner FROM markets").fetchone()==("Up",)
    with pytest.raises(store.sqlite3.OperationalError):
        reader.execute("DELETE FROM markets")
    reader.close()


def test_connection_reset_retries_once(monkeypatch):
    from unittest.mock import Mock
    session = Mock()
    response = Mock(status_code=200)
    response.json.return_value = {"ok": True}
    session.get.side_effect = [collect.requests.ConnectionError(), response]
    monkeypatch.setattr(collect.time, "sleep", lambda delay: None)
    assert collect.fetch(session, "https://example.org") == {"ok": True}
    assert session.get.call_count == 2


def test_incomplete_page_is_not_a_finished_market(monkeypatch):
    page = {"data":[], "pagination":{"has_more": True, "next_cursor":None}}
    monkeypatch.setattr(collect,"fetch",lambda *a,**k:page)
    with pytest.raises(ValueError,match="Incomplete"):
        list(collect.activity(None,"abc"))

def test_lifetime_calls(db,monkeypatch):
    rows = [fill(100,"Down",.3),fill(300,"Up",.6),
            dict(fill(104,"Down",.4),side="SELL"),
            dict(fill(600,"Up",.2),proxy_wallet="Late"),
            dict(fill(88,"Down",.8),side="SELL",proxy_wallet="Seller")]
    monkeypatch.setattr(collect,"outcome",lambda *a:("abc",{"Up":"a","Down":"b"},"Down",("feed",11,9)))
    monkeypatch.setattr(collect,"minute_prices",lambda *a:{})
    monkeypatch.setattr(collect,"activity",lambda *a:rows)
    for _ in range(2):
        collect.save_market(None,db,"BTC",300)
    assert db.execute("SELECT count(*) FROM fills").fetchone()==(5,)
    assert db.execute("SELECT reference,final FROM imports").fetchone()==(11,9)
    assert db.execute("SELECT side FROM entries").fetchone()==("Up",)
    assert db.execute("SELECT elapsed,side,bought_both,sold,correct FROM directions").fetchall()==[(-200,"Down",1,1,1)]
    assert db.execute("SELECT correct,total FROM accuracy WHERE total>0").fetchall()==[(1,1)]
    client=app.server.test_client()
    assert b"100.0%" in client.get("/observatory/?minimum=1&rank=first").data
    assert b"100.0%" in client.get("/observatory/?minimum=1&early=1").data
    assert b"ETH study" in client.get("/observatory/?study=1").data


def test_failed_import(db,monkeypatch):
    monkeypatch.setattr(collect,"outcome",lambda *a:("abc",{"Up":"a","Down":"b"},"Up",(None,None,None)))
    monkeypatch.setattr(collect,"minute_prices",lambda *a:{})
    def broken(*args):
        yield fill(301,"Up",.4)
        raise ValueError("incomplete")
    monkeypatch.setattr(collect,"activity",broken)
    with pytest.raises(ValueError):
        collect.save_market(None,db,"BTC",300)
    assert db.execute("SELECT count(*) FROM imports").fetchone()==(0,)
    assert db.execute("SELECT count(*) FROM fills").fetchone()==(0,)


def test_net_boundaries():
    from positions import positions
    trades = [(299,"a","BUY","Up",0.1), (299,"a","BUY","Up",0.2),
              (300,"a","BUY","Down",0.3), (360,"a","SELL","Up",0.3),
              (479,"a","SELL","Down",0.3), (539,"a","BUY","Up",1),
              (540,"a","BUY","Down",2), (299,"b","SELL","Down",1)]
    assert {a:v[:5] for a,v,_,_ in positions(reversed(trades),300)} == {
        "a": (0.3,0,-0.3,0,1), "b": (1,1,1,1,1)
    }


def test_net_rebuild(db):
    from positions import rebuild
    for symbol, start, winner in [("BTC",300,"Up"),("BTC",600,"Up"),("ETH",300,"Down")]:
        db.execute("INSERT INTO markets VALUES (?,?,?,0)",(symbol,start,winner))
        db.execute("INSERT INTO imports(symbol,start) VALUES (?,?)",(symbol,start))
        db.execute("""INSERT INTO fills(symbol,start,ts,account,action,side,size)
                      VALUES (?,?,?,'a','BUY','Up',1)""",(symbol,start,start))
    for _ in range(2):
        rebuild(db)
    assert db.execute("SELECT t0,t1,t4_total FROM accuracy WHERE symbol='BTC'").fetchone()==(None,100,2)
    client = app.server.test_client()
    assert b"66.7%" in client.get("/observatory/?rank=t1&minimum=1").data
    assert b"No matches" in client.get("/observatory/?rank=t0&minimum=1").data
    assert client.get("/observatory/?rank=t5").status_code==400
