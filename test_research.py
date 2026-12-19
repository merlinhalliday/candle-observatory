import sqlite3
from unittest.mock import Mock

import pytest
from positions import positions, score_market
from research import compare, DAY
from watch import qualify, select_accounts, history
import store


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(store,"DB",tmp_path/"study.sqlite")
    db = store.connect()
    yield db
    db.close()


def test_exposure():
    rows = [(-1,"a","BUY","Up",100),(60,"a","SELL","Up",120),
            (180,"a","BUY","Up",70),(300,"a","SELL","Up",1000),
            (299,"b","SELL","Down",4),(150,"a","BUY","Up",100),
            (150,"a","BUY","Down",100)]
    result = {a:(v[-1],r) for a,v,r,_ in positions(reversed(rows),0)}
    assert result == {"a":(9600,2),"b":(4,0)}


def test_selection(db):
    for i in range(12):
        for j in range(49 if i==11 else 50):
            start = j*3600 + (9*DAY if i>=10 else 0)
            db.execute("INSERT OR IGNORE INTO markets VALUES ('BTC',?,'Up',0)",(start,))
            db.execute("""INSERT INTO net_positions(symbol,start,account,t0,overall)
                       VALUES ('BTC',?,?,1,2)""",(start,str(i).zfill(2)))
    assert select_accounts(db,12*DAY)=={str(i).zfill(2) for i in range(11)}


def test_expiry(db):
    qualify(db,["a","b"],1)
    qualify(db,["a"],7*DAY+1)
    assert db.execute("SELECT count(*) FROM accounts_of_interest").fetchone()==(2,)
    qualify(db,[],7*DAY+2)
    assert db.execute("SELECT * FROM accounts_of_interest").fetchall()==[("a",7*DAY+1)]
    qualify(db,["b"],9*DAY)
    assert db.execute("SELECT first_qualified FROM accounts WHERE account='b'").fetchone()==(1,)


def test_comparison(db):
    qualify(db,["a"],1000)
    for start in (300,900,1200,1200+DAY*8):
        db.execute("INSERT INTO markets VALUES ('BTC',?,'Up',?)",(start,start+300))
        db.execute("INSERT INTO imports(symbol,start,recorded) VALUES ('BTC',?,?)",(start,start+300))
        for a,s in [("a","Up"),("b","Down")]:
            db.execute("""INSERT INTO fills(symbol,start,ts,account,action,side,size)
                      VALUES ('BTC',?,?,?,'BUY',?,1)""",(start,start-1,a,s))
        score_market(db,"BTC",start,"Up")
    qualify(db,[],DAY*10)
    compare(db,DAY*10)
    assert db.execute("""SELECT days,calls,peers_pct FROM samples
                       WHERE asset='BTC' AND metric='t0' ORDER BY days""").fetchall()==[
                       (0,1,0),(7,1,0),(14,2,0),(30,2,0)]
    for view in ("watchlist","specialisation","persistence","exposure_accuracy"):
        db.execute("SELECT * FROM "+view).fetchall()


def test_private_identity(db):
    from app import server
    from collect import save_accounts
    with db:
        save_accounts(db,[("abc","0x"+"a"*40,"private-name")])
        db.execute("""INSERT INTO accuracy(account,symbol,correct,total,overall_correct,overall_total)
                      VALUES ('abc','ETH',1,1,1,1)""")
    response = server.test_client().get("/observatory/?minimum=1&rank=overall")
    assert response.status_code==200 and b"100.0%" in response.data
    assert b"private-name" not in response.data and b"polymarket.com/profile/" not in response.data
    assert b"0xaaaaaaaa" not in response.data


def test_screen_and_forward(db):
    from screen import freeze
    from judge import report, sign_test
    assert sign_test([1]*10)==1/1024
    freeze(db,["a"],300)
    freeze(db,["b"],900)
    assert db.execute("SELECT count(*) FROM trials").fetchone()==(5,)
    for t,reason in [(300,"ok"),(600,"ok"),(900,"late feed")]:
        db.execute("INSERT INTO markets VALUES ('BTC',?,'Up',?)",(t,t+300))
        db.execute("INSERT INTO checks VALUES (?,0,'BTC',?,?,?,.4,.6,.05,?,?)",
                   (t,t+2,t+8,reason,t+7,t+7))
        db.execute("INSERT INTO signals VALUES (?,0,'BTC','a',1)",(t,))
    report(db,3600)
    assert db.execute("""SELECT detected,trades,wins,net_cents FROM results
                      WHERE minute=0 AND strategy='follow'""").fetchone()==(2,1,1,57.8)


def test_live():
    from live import observe, ask
    from collect import identity
    row = dict(timestamp=299,side="BUY",outcome="Up",proxy_wallet="a",size=1)
    a = identity(row)[0]
    assert observe([row,dict(row,timestamp=300,side="SELL")],{a},300)=={a:1}
    assert observe([row,dict(row,outcome="Down")],{a},300)=={}
    book = dict(asks=[dict(price=.6,size=10),dict(price=.4,size=5)],market="m",
                timestamp=123000,min_order_size=5,asset_id="u")
    assert ask(book,"u","m")==(.5,123)
    book["asks"].pop(0)
    with pytest.raises(ValueError):
        ask(book,"u","m")


def test_on_demand(db,capsys):
    from collect import save_accounts
    save_accounts(db,[("abc","wallet",None)])
    client=Mock()
    client.get.return_value.json.return_value=dict(
        data=[dict(proxy_wallet="wallet",timestamp=10)],pagination=dict(next_cursor=None))
    history(db,client,"abc",0)
    assert "wallet" in capsys.readouterr().out
    assert not db.execute("SELECT name FROM sqlite_master WHERE name='account_activity'").fetchone()


def test_nominations(db):
    from screen import screen
    for i in range(105):
        t = i*1800
        for symbol in ("ETH","BTC"):
            db.execute("INSERT INTO markets VALUES (?,?,'Up',?)",(symbol,t,t+300))
            db.execute("INSERT INTO prices VALUES (?,?,.5,.5)",(symbol,t))
            db.execute("INSERT INTO net_positions(symbol,start,account,t0) VALUES (?,?,'a',1)",(symbol,t))
    ranked = screen(db,3*DAY)
    assert ranked[0][:6]==("a",0,105,210,3,100)


def test_final_thresholds():
    from judge import measure
    rows = [(d*DAY+j*300,1,.4,.6,.05) for d in range(30) for j in range(10)]
    assert measure(rows,0,False,100,100,False)[-1]=="collecting"
    assert measure(rows,0,False,100,94,True)[-1]=="insufficient coverage"
    assert measure(rows,0,False,100,100,True)[-1]=="passed paper test"
    assert measure(rows,0,True,100,100,True)[-1]=="inconclusive"
    # Winning every favourite still cannot beat the favourite baseline.
    assert measure([(t,h,q,p,f) for t,h,p,q,f in rows],0,False,100,100,True)[-1]=="inconclusive"


def test_history_summary(db,capsys):
    from collect import save_accounts
    from watch import recover
    save_accounts(db,[("abc","wallet",None)])
    client = Mock()
    item = dict(proxy_wallet="wallet",timestamp=100,type="TRADE",side="BUY",usdc_size="3.50")
    client.get.return_value.json.return_value=dict(data=[item,item],pagination=dict(next_cursor=None))
    history(db,client,"abc",0,True)
    assert "TRADE BUY, 2, 7.00" in capsys.readouterr().out
    recover(db,client,["not_in_accounts"])


def test_monitor_views(db):
    for view in ("historical_replay","paper_monitor","paper_progress","candidates","paper_results","paper_calls"):
        db.execute("SELECT * FROM "+view).fetchall()


def test_replay_uses_later_mark(db):
    db.execute("INSERT INTO trials VALUES (600,'a',0)")
    db.execute("INSERT INTO markets VALUES ('ETH',300,'Up',600)")
    db.execute("INSERT INTO net_positions(symbol,start,account,t0) VALUES ('ETH',300,'a',1)")
    db.execute("INSERT INTO prices VALUES ('ETH',300,.4,.6)")
    assert db.execute("SELECT count(*) FROM historical_replay").fetchone()==(0,)
    db.execute("INSERT INTO prices VALUES ('ETH',360,.6,.4)")
    assert db.execute("SELECT follow_cents FROM historical_replay").fetchone()==(38.76,)
