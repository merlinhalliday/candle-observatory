import json
import time

import pytest

import store
from collect import Book, pack
from scores import consensus, record, resolve, votes


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB", tmp_path / "test.sqlite")
    db = store.connect()
    yield db
    db.close()


def test_depth():
    book = Book()
    assert book.snapshot(time.time()) is None
    book.reset({"bids":[[1, 3],[2, 5]], "asks":[[4,7]]})
    book.change("buy", 2, 0)
    assert book.snapshot(time.time()) == [[(1,3)],[(4,7)]]
    book.change("BUY", 5, 1)
    assert book.snapshot(time.time()) is None
    book.reset({"bids":[], "asks":[{"price":"0.8","size":"6"}]})
    assert book.snapshot(time.time()+16) is None
    state = {"coinbase":{}, "BTC":(300, {"Up":book})}
    assert json.loads(pack(state, "BTC", 600)) == [None]*3


def test_history_survives_compression(db):
    db.executemany("INSERT INTO samples VALUES ('BTC',?,?)", [(599,"[1]"),(600,"[2]")])
    store.compress(db,600)
    assert store.history(db,"BTC",599,601) == {599:[1],600:[2]}
    assert store.history(db,"BTC",600,601) == {600:[2]}


def test_ballots():
    rows = [dict(proxy_wallet="a",side=s,outcome=o,size=n)
            for s,o,n in [("BUY","Up",5),("SELL","Up",3),("BUY","Down",3)]]
    assert list(votes(rows).values()) == ["Down"]
    assert not votes(rows + [dict(proxy_wallet="a",side="SELL",outcome="Down",size=1)])
    assert not votes(rows[1:2])


def test_reading_is_frozen_and_scored_once(db):
    start = store.candle()+300
    db.executemany("INSERT INTO scores VALUES ('BTC',?,?,?)",
                   [("a",22,40), ("b",14,25), ("c",24,24), ("d",13,25)])
    record(db,"BTC",start,{"a":"Up","b":"Up","c":"Down","d":"Down"},True)
    record(db,"BTC",start,{"a":"Down"},False)
    assert db.execute("SELECT up,down FROM rounds").fetchone() == (2,0)
    resolve(db,"BTC",start,None)
    resolve(db,"BTC",start,"Down")
    resolve(db,"BTC",start,"Down")
    assert db.execute("SELECT correct,total FROM scores WHERE account='a'").fetchone() == (23,41)
    assert consensus(2,0) == "Up"
    assert consensus(3,1) == "Split"
    assert consensus(0,1) == "Too few votes"


def test_dashboard(db):
    from app import server, refresh
    assert server.test_client().get("/observatory/").status_code == 200
    assert refresh("BTC",None,1)[1] == "WAITING"
