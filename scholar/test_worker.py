import json
import sqlite3
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from scholar import worker
from collect import identity


def definition():
    return dict(hypothesis="h",rule="r",evaluation="e",pass_if="p",source="s",
                period=900,phase=60,offset=120,shares=10,days=20,delay=5,
                slug="example-{start}",accounts=["0"*16])


def test_frozen_registration(tmp_path):
    db = sqlite3.connect(":memory:")
    worker.setup(db)
    p = tmp_path/"study.json"
    p.write_text(json.dumps(definition()))
    worker.register(db,p,61)
    assert db.execute("SELECT first,until FROM studies").fetchone()==(960,960+20*86400)
    with pytest.raises(sqlite3.IntegrityError):
        worker.register(db,p,63)
    p.write_text(json.dumps(dict(definition(),offset=900)))
    with pytest.raises(ValueError):
        worker.register(db,p,63)


def test_study_limit_and_repeat(tmp_path,monkeypatch):
    monkeypatch.setattr(worker,"ROOT",tmp_path)
    (tmp_path/"records").mkdir()
    folder = tmp_path/"lab"/"experiments"
    folder.mkdir(parents=True)
    for n in range(32):
        (folder/f"{n}.json").write_text(json.dumps(definition()))
    monkeypatch.setattr(worker.time,"time",lambda:61)
    monkeypatch.setattr(worker.shutil,"disk_usage",lambda path: Mock(free=100*1024**3))
    worker.run()
    worker.run()
    db = sqlite3.connect(tmp_path/"records"/"experiments.sqlite")
    assert db.execute("SELECT count(*) FROM studies").fetchone()==(30,)


def test_delayed_depth_and_signal(monkeypatch):
    row = dict(proxy_wallet="example",timestamp=1079,side="BUY",outcome="Up",size=3)
    account = identity(row)[0]
    spec = dict(definition(), accounts=[account])
    feed = Mock(sent=1086,received=1088)
    info = dict(conditionId="market",slug="example-960",closed=False,
                endDate=datetime.fromtimestamp(1860,timezone.utc).isoformat(),
                outcomes='["Up","Down"]',clobTokenIds='["u","d"]',feeSchedule={"rate":.05})
    book = dict(asset_id="u",market="market",timestamp=1087000,min_order_size=5,
                asks=[{"price":.5,"size":7},{"price":.6,"size":5}],bids=[{"price":.48}])
    feed.read.side_effect=[info]+[book,dict(book,asset_id="d")]*2
    def trades(feed,condition):
        feed.ages=[2]
        feed.pages=[{}]
        return [row,dict(row,timestamp=1080)]
    monkeypatch.setattr(worker,"activity",trades)
    monkeypatch.setattr(worker.time,"sleep",lambda n:None)
    monkeypatch.setattr(worker.time,"time",Mock(side_effect=[1081,1082,1088]))
    data = {"slug":"example-960"}
    assert worker.capture(feed,spec,960,1080,data)=="ok"
    assert data["net"]=={account:3}
    assert data["Up"]["price"]==pytest.approx(.53)
    assert data["Up"]["bid"]==.48
    assert data["Down"]["depth"]==12
    assert data["timing"]["entry_Up"]==dict(sent=1086,received=1088,before_entry=False)


def test_cached_feeds_cannot_be_scored(monkeypatch):
    def cached(feed, condition):
        feed.ages = [244]
        return []
    monkeypatch.setattr(worker,"activity",cached)
    feed = Mock()
    feed.read.return_value = dict(slug="example-960",closed=False,conditionId="market",
                     endDate=datetime.fromtimestamp(1860,timezone.utc).isoformat())
    assert worker.capture(feed,definition(),960,1080,{"slug":"example-960"})=="cached feed"


def test_schedule_and_jobs(tmp_path,monkeypatch):
    from scholar import run as harness

    monkeypatch.setattr(harness, "LAB", tmp_path)
    (tmp_path/"jobs").mkdir()
    (tmp_path/"jobs/history.json").touch()
    start = datetime(2026,12,31,4,15,tzinfo=timezone.utc)
    prompt = harness.schedule(start)
    assert "2026-12-31T06:55:00+00:00" in prompt
    assert "2027-01-01T04:15:00+00:00" in prompt
    assert "history" in prompt
    assert "2026-12-31T04:15:00+00:00" in harness.schedule(start.replace(hour=0))


def test_published_report_and_preserved_plan(tmp_path,monkeypatch):
    from scholar import run as harness

    lab,records = tmp_path/"lab",tmp_path/"records"
    lab.mkdir()
    records.mkdir()
    (lab/"HYPOTHESES.md").write_text("first hypothesis")
    monkeypatch.setattr(harness,"ROOT",tmp_path)
    monkeypatch.setattr(harness,"LAB",lab)
    monkeypatch.setattr(harness,"RECORDS",records)
    monkeypatch.setattr(harness.shutil,"disk_usage",lambda path: Mock(free=100*1024**3))

    def simulate(prompt,pending,previous):
        assert "WARNING training scratch unavailable" in prompt
        pending.write_text("today's results")
        return 0,"id",{"input_tokens":120}

    monkeypatch.setattr(harness.subprocess,"run",Mock(return_value=Mock(returncode=0)))
    monkeypatch.setattr(harness,"invoke",simulate)
    harness.run()
    assert json.loads((records/"usage.jsonl").read_text())["tokens"]["input_tokens"]==120
    (lab/"HYPOTHESES.md").write_text("later hypothesis")
    report, = records.glob("*.md")
    assert report.read_text().startswith("today's results\n\nStorage at start | ")
    assert "WARNING training scratch unavailable" in report.read_text()
    assert (records/"plans"/report.name).read_text()=="first hypothesis"


@pytest.mark.parametrize("age,status", [("240","cached feed"),("0","flat"),(None,"unknown freshness")])
def test_real_http_path(monkeypatch,age,status):
    from requests import Response, Session
    def get(session,url,**kw):
        r=Response()
        r.status_code=200
        if url.endswith("/trades"):
            assert kw["params"]["limit"]==500
            if age is not None:
                r.headers["Age"]=age
            payload={"data":[],"pagination":{"next_cursor":None,"has_more":False}}
        else:
            payload={"slug":"example-960","closed":False,"conditionId":"m",
                     "endDate":datetime.fromtimestamp(1860,timezone.utc).isoformat()}
        r._content=json.dumps(payload).encode()
        return r
    monkeypatch.setattr(Session,"get",get)
    monkeypatch.setattr(worker.time,"time",lambda:1081)
    monkeypatch.setattr(worker.time,"sleep",lambda n:None)
    with worker.Feed() as f:
        data={"slug":"example-960"}
        assert worker.capture(f,definition(),960,1080,data)==status
        assert data["cache_age"]==[int(age) if age else None]


def test_followup(tmp_path,monkeypatch):
    from scholar import run
    monkeypatch.setattr(run,"LAB",tmp_path)
    monkeypatch.setattr(run,"RECORDS",tmp_path)
    queue = tmp_path/"followups"
    queue.mkdir()
    (queue/"due.json").write_text(json.dumps(dict(utc="2025-01-01T12:00:00Z",thread="topic",question="Investigate")))
    now = datetime(2026,1,1,tzinfo=timezone.utc)
    assert run.read_request(now)==("topic","Investigate")
    assert run.read_request(now) is None


def test_custom_jobs(tmp_path,monkeypatch):
    from scholar import jobs
    monkeypatch.setattr(jobs,"LAB",tmp_path)
    folder = tmp_path/"jobs"
    folder.mkdir()
    (folder/"demo.json").write_text('{"every_seconds":0}')
    assert not jobs.declarations()
    (folder/"demo.py").write_text("print(1)")
    assert jobs.declarations()["demo"][1]==60
    (folder/"demo.json").unlink()
    assert not jobs.declarations()
