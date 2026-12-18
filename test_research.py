import sqlite3
from unittest.mock import Mock

import pytest
from positions import positions, score_market
from research import compare, DAY
from watch import qualify, select_accounts, sync_page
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


def test_activity_pages(db):
    qualify(db,["a"],1)
    db.execute("UPDATE accounts SET wallet='wallet'")
    db.row_factory = sqlite3.Row
    client = Mock()
    row = dict(timestamp=100,type="TRADE",proxy_wallet="wallet",transaction_hash="tx")
    page = client.get.return_value.json
    page.return_value = dict(data=[row],pagination=dict(next_cursor="next"))
    sync_page(db,client,"a")
    page.return_value = dict(data=[row,dict(row,price=.4)],pagination=dict(next_cursor=None))
    sync_page(db,client,"a",True)
    assert client.get.call_args.kwargs["params"]["cursor"]=="next"
    page.return_value = dict(data=[row,row,dict(row,price=.4)],pagination=dict(next_cursor=None))
    sync_page(db,client,"a")
    assert db.execute("SELECT count(*) FROM account_activity").fetchone()[0]==3
    assert db.execute("SELECT complete FROM account_sync").fetchone()[0]==1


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
    for view in ("watchlist","specialisation","persistence","exposure_accuracy","activity_summary"):
        db.execute("SELECT * FROM "+view).fetchall()


def test_wrong_wallet_and_broken_cursor(db):
    qualify(db,["a"],1)
    db.execute("UPDATE accounts SET wallet='wallet'")
    db.row_factory = sqlite3.Row
    client = Mock()
    page = client.get.return_value.json
    row = dict(timestamp=100,type="TRADE",proxy_wallet="wrong")
    page.return_value = dict(data=[row],pagination=dict(next_cursor=None))
    with pytest.raises(ValueError):
        sync_page(db,client,"a")
    page.return_value = dict(data=[],pagination=dict(next_cursor=None,has_more=True))
    with pytest.raises(ValueError):
        sync_page(db,client,"a")
    assert db.execute("SELECT synced FROM account_sync").fetchone()[0] is None
    assert db.execute("SELECT count(*) FROM account_activity").fetchone()[0]==0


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
