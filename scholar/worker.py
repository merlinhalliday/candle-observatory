"""One minute of public observations for separately registered paper studies."""
from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import time

import requests

sys.path.insert(0, "/opt/observatory/study")
from collect import DATA, GAMMA, activity
from live import BOOK, observe

ROOT = Path("/var/lib/scholar/work")
DAY = 86400
ERRORS = (requests.RequestException, KeyError, TypeError, ValueError, IndexError)


class Feed(requests.Session):
    last = 0
    ages = None

    def get(self, *args, **kwargs):
        time.sleep(max(0,self.last+0.51-time.monotonic()))
        self.last = time.monotonic()
        kwargs["timeout"] = 4
        trades = args[0]==DATA+"/trades"
        if trades:
            kwargs["params"] = dict(kwargs["params"],limit=500)
        self.sent = time.time()
        response = super().get(*args,**kwargs)
        self.received = time.time()
        if trades and response.ok:
            age = response.headers.get("Age")
            self.ages.append(int(age) if age is not None else None)
            page = {k:response.headers.get(k) for k in ("Date","X-Cache","Cache-Control")}
            page.update(sent=self.sent,received=self.received)
            self.pages.append(page)
        return response

    def read(self, url, **params):
        response = self.get(url,params=params)
        response.raise_for_status()
        return response.json()


def register(db, path, now):
    if path.is_symlink() or path.stat().st_size>16384 or not path.is_file():
        raise ValueError("Expected a small regular JSON file")
    spec = json.loads(path.read_text())
    if not isinstance(spec,dict):
        raise ValueError("Expected object")
    for field in ("hypothesis","rule","evaluation","pass_if","source"):
        if not isinstance(spec[field],str) or not spec[field].strip():
            raise ValueError(field)
    for field in ("period","offset","phase","delay","shares","days"):
        if type(spec[field]) is not int:
            raise ValueError(field)
    period = spec["period"]
    if not (60<=period<=DAY and period%60==0 and 0<=spec["phase"]<period
            and spec["phase"]%60==0 and 0<=spec["offset"]<period
            and spec["offset"]%60==0 and 1<=spec["days"]
            and 1<=spec["delay"]<=15 and 1<=spec["shares"]<=100):
        raise ValueError("Timing or size")
    if not re.fullmatch(r"[a-z0-9-]+\{start\}",spec["slug"]):
        raise ValueError("slug")
    accounts = spec["accounts"]
    if not isinstance(accounts,list) or not 1<=len(accounts)<=100 or not all(
            re.fullmatch("[a-f0-9]{16}",a) for a in accounts):
        raise ValueError("accounts")
    # Start at the next opening. Never replace an earlier definition.
    first = now + period - (now-spec["phase"])%period
    db.execute("INSERT INTO studies VALUES (?,?,?,?,?)",
               (path.stem,now,first,first+DAY*spec["days"],json.dumps(spec)))


def price(book, token, condition, shares):
    if book["asset_id"]!=token or book["market"].lower()!=condition.lower():
        raise ValueError("Market mismatch")
    need = shares
    cost = 0
    asks = sorted((float(r["price"]),float(r["size"])) for r in book["asks"])
    bid = max((float(r["price"]) for r in book["bids"]),default=None)
    for p,size in asks:
        take = min(need,size)
        cost += take*p
        need -= take
        if need<=0:
            break
    executable = not need and shares>=float(book["min_order_size"]) and cost>=1
    return dict(bid=bid,ask=asks[0][0] if asks else None,depth=sum(x[1] for x in asks),
                price=cost/shares if executable else None,book_ts=float(book["timestamp"])/1000)


def capture(feed, spec, start, cutoff, data):
    market = feed.read(GAMMA+data["slug"])
    if market["slug"]!=data["slug"] or market["closed"]:
        return "unavailable"
    if int(datetime.fromisoformat(market["endDate"]).timestamp())!=start+spec["period"]:
        return "wrong end"
    condition = market["conditionId"]
    data["reader"] = 2
    feed.ages,feed.pages = [],[]
    net = observe(activity(feed,condition),spec["accounts"],cutoff)
    seen = time.time()
    data.update(condition=condition,seen=seen,net=net,cache_age=feed.ages,pages=feed.pages)
    if any(age>15 for age in feed.ages if age is not None):
        return "cached feed"
    if not feed.ages or any(age is None and "miss" not in (page["X-Cache"] or "").lower()
                             for age,page in zip(feed.ages,feed.pages)):
        return "unknown freshness"
    if seen>cutoff+15:
        return "late"
    if not net:
        return "flat"
    data["fees"] = market.get("feeSchedule") if market.get("feesEnabled") is not False else {"rate":0}
    if not data["fees"]:
        return "unknown fees"
    tokens = dict(zip(json.loads(market["outcomes"]),json.loads(market["clobTokenIds"]),strict=True))
    data["entry_due"] = seen+spec["delay"]
    data["timing"] = {}
    for phase in ("initial","entry"):
        if phase=="entry":
            time.sleep(max(0,seen+spec["delay"]-time.time()))
        target = data if phase=="entry" else data.setdefault("initial",{})
        for side in ("Up","Down"):
            token = tokens[side]
            target[side] = price(feed.read(BOOK,token_id=token),token,condition,spec["shares"])
            data["timing"][phase+"_"+side] = dict(sent=feed.sent,received=feed.received,
                before_entry=target[side]["book_ts"]<data["entry_due"])
    data["quoted"] = time.time()
    if data["quoted"]>=min(start+spec["period"],cutoff+40):
        return "late quote"
    times = [data[s]["book_ts"] for s in ("Up","Down")]
    if min(times)<seen or max(times)>data["quoted"]+2 or max(times)-min(times)>5:
        return "stale"
    return "ok" if all(data[s]["price"] for s in ("Up","Down")) else "thin"


def setup(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS studies (
          id TEXT PRIMARY KEY, registered INTEGER, first INTEGER, until INTEGER, spec TEXT);
        CREATE TABLE IF NOT EXISTS observations (
          id TEXT, start INTEGER, due INTEGER, status TEXT, data TEXT, winner TEXT,
          PRIMARY KEY(id,start)) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS pending ON observations(due) WHERE winner IS NULL AND status='ok';
    """)


def run():
    if shutil.disk_usage(ROOT).free<128*1024**2 or shutil.disk_usage("/").free<10*1024**3:
        raise SystemExit("Space reserve reached")
    db = sqlite3.connect(ROOT/"records/experiments.sqlite")
    setup(db)
    now = int(time.time())
    minute = now//60*60
    active = db.execute("SELECT count(*) FROM studies WHERE until>?",(now,)).fetchone()[0]
    for path in sorted((ROOT/"lab/experiments").glob("*.json")):
        if active>=30:
            break
        if db.execute("SELECT 1 FROM studies WHERE id=?",(path.stem,)).fetchone():
            continue
        try:
            with db:
                register(db,path,now)
            active += 1
        except (*ERRORS,OSError) as exc:
            print("Rejected",path.name,type(exc).__name__)
    studies = db.execute("SELECT id,first,spec FROM studies WHERE first<=? AND until>? ORDER BY id",
                         (minute,minute)).fetchall()
    with Feed() as feed:
        # Rotate priority when studies compete for a checkpoint.
        shift = minute//60 % max(1,len(studies))
        for name,first,raw in studies[shift:]+studies[:shift]:
            spec = json.loads(raw)
            start = minute-spec["offset"]
            if start<first or (start-first)%spec["period"]:
                continue
            if db.execute("SELECT 1 FROM observations WHERE id=? AND start=?",(name,start)).fetchone():
                continue
            data = {"slug":spec["slug"].format(start=start)}
            status = "missed"
            if time.time()<minute+12:
                try:
                    status = capture(feed,spec,start,minute,data)
                except ERRORS as exc:
                    status = type(exc).__name__
            with db:
                db.execute("INSERT INTO observations VALUES (?,?,?,?,?,NULL)",
                           (name,start,start+spec["period"]+600,status,json.dumps(data)))
        pending = db.execute("""SELECT id,start,data FROM observations WHERE winner IS NULL
                          AND status='ok' AND due<=? ORDER BY due LIMIT 10""",(now,)).fetchall()
        for name,start,raw in pending:
            if time.time()>minute+43:
                break
            winner = None
            try:
                data = json.loads(raw)
                market = feed.read(GAMMA+data["slug"])
                prices = json.loads(market["outcomePrices"])
                if (market["closed"] and market["conditionId"]==data["condition"]
                        and sorted(prices)==["0","1"]):
                    winner = json.loads(market["outcomes"])[prices.index("1")]
            except ERRORS:
                pass
            with db:
                db.execute("UPDATE observations SET winner=?,due=? WHERE id=? AND start=?",
                           (winner,now+1800,name,start))


if __name__=="__main__":
    run()
