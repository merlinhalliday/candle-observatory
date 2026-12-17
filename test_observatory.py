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
    return dict(timestamp=t, outcome=side, price=price, size=size, proxy_wallet="Example")


def test_earliest_buy_weighted_and_two_sided():
    rows = [fill(400,"Down",.4),fill(310,"Up",.4),fill(310,"Up",.8,3)]
    account, seconds, side, price, both = next(collect.first_entries(rows,300))
    assert len(account)==16 and "Example" not in account
    assert (seconds,side,both)==(10,"Up",1)
    assert price == pytest.approx(.7)
    assert list(collect.first_entries(rows+[fill(310,"Down",.6)],300)) == []


def test_window_and_cursor(monkeypatch):
    def page(session,url,**params):
        times = [600,599] if "cursor" not in params else [300,299]
        rows = [dict(timestamp=t,condition_id="abc",side="BUY") for t in times]
        rows.append(dict(timestamp=310,condition_id="abc",side="SELL"))
        return {"data":rows, "pagination":{"next_cursor":"two"}}
    monkeypatch.setattr(collect,"fetch",page)
    assert [r["timestamp"] for r in collect.purchases(None,"abc",300)] == [599,300]


def test_settlement_once(db,monkeypatch):
    monkeypatch.setattr(collect,"outcome",lambda *a:None)
    collect.save_market(None,db,"ETH",300)
    assert not db.execute("SELECT * FROM markets").fetchall()
    monkeypatch.setattr(collect,"outcome",lambda *a:("abc",{"Up":"a","Down":"b"},"Up"))
    monkeypatch.setattr(collect,"minute_prices",lambda *a:{300:.5})
    monkeypatch.setattr(collect,"purchases",lambda *a:[fill(350,"Up",.8)])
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
        list(collect.purchases(None,"abc",300))
