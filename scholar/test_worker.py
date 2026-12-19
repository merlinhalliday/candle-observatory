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
    for n in range(12):
        (folder/f"{n}.json").write_text(json.dumps(definition()))
    monkeypatch.setattr(worker.time,"time",lambda:61)
    monkeypatch.setattr(worker.shutil,"disk_usage",lambda path: Mock(free=100*1024**3))
    worker.run()
    worker.run()
    db = sqlite3.connect(tmp_path/"records"/"experiments.sqlite")
    assert db.execute("SELECT count(*) FROM studies").fetchone()==(10,)


def test_delayed_depth_and_signal(monkeypatch):
    row = dict(proxy_wallet="example",timestamp=1079,side="BUY",outcome="Up",size=3)
    account = identity(row)[0]
    spec = dict(definition(), accounts=[account])
    feed = Mock()
    info = dict(conditionId="market",slug="example-960",closed=False,
                endDate=datetime.fromtimestamp(1860,timezone.utc).isoformat(),
                outcomes='["Up","Down"]',clobTokenIds='["u","d"]',feeSchedule={"rate":.05})
    book = dict(asset_id="u",market="market",timestamp=1087000,min_order_size=5,
                asks=[{"price":.5,"size":7},{"price":.6,"size":5}],bids=[{"price":.48}])
    feed.read.side_effect=[info]+[book,dict(book,asset_id="d")]*2
    monkeypatch.setattr(worker,"activity",lambda *args:[row,dict(row,timestamp=1080)])
    monkeypatch.setattr(worker.time,"sleep",lambda n:None)
    monkeypatch.setattr(worker.time,"time",Mock(side_effect=[1081,1082,1088]))
    data = {"slug":"example-960"}
    assert worker.capture(feed,spec,960,1080,data)=="ok"
    assert data["net"]=={account:3}
    assert data["Up"]["price"]==pytest.approx(.53)
    assert data["Up"]["bid"]==.48
    assert data["Down"]["depth"]==12


def test_cached_feeds_cannot_be_scored(monkeypatch):
    def cached(feed, condition):
        feed.ages = [244]
        return []
    monkeypatch.setattr(worker,"activity",cached)
    feed = Mock()
    feed.read.return_value = dict(slug="example-960",closed=False,conditionId="market",
                     endDate=datetime.fromtimestamp(1860,timezone.utc).isoformat())
    assert worker.capture(feed,definition(),960,1080,{"slug":"example-960"})=="cached feed"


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

    def simulate(cmd,**kwargs):
        if cmd[1]=="exec":
            assert cmd[cmd.index("--model")+1]=="gpt-6.3-astra"
            assert 'model_reasoning_effort="medium"' in cmd
            harness.Path(cmd[cmd.index("-o")+1]).write_text("today's results")
        return Mock(returncode=0)

    monkeypatch.setattr(harness.subprocess,"run",simulate)
    harness.run()
    (lab/"HYPOTHESES.md").write_text("later hypothesis")
    report, = records.glob("*.md")
    assert report.read_text()=="today's results"
    assert (records/"plans"/report.name).read_text()=="first hypothesis"
