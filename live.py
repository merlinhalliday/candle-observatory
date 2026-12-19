"""Read-only minute snapshots. Never replay a missed live observation."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import shutil
import time

import requests

from collect import GAMMA, activity, identity
from store import connect, DB, SYMBOLS, candle

BOOK = "https://clob.polymarket.com/book"
SIZE = 10


def observe(rows, accounts, cutoff):
    net = Counter()
    for row in rows:
        account = identity(row)[0]
        if account not in accounts or row["timestamp"]>=cutoff:
            continue
        if row["side"] not in ("BUY","SELL") or row["outcome"] not in ("Up","Down"):
            raise ValueError("Unknown fill")
        positive = (row["side"]=="BUY")==(row["outcome"]=="Up")
        delta = round(float(row["size"])*1_000_000)
        net[account] += delta if positive else -delta
    return {a:v/1_000_000 for a,v in net.items() if v}


def ask(book, token, condition):
    if book["asset_id"]!=token or book["market"].lower()!=condition.lower():
        raise ValueError("Wrong market")
    if float(book["min_order_size"])>SIZE:
        raise ValueError("Minimum size")
    remaining = SIZE
    cost = 0.
    for price,size in sorted((float(r["price"]),float(r["size"])) for r in book["asks"]):
        take = min(remaining,size)
        cost += take*price
        remaining -= take
        if remaining<=0 and 1<=cost<=9:
            return cost/SIZE, float(book["timestamp"])/1000
        if remaining<=0:
            break
    raise ValueError("Outside price or size limits")


def get(session,url,**params):
    response = session.get(url,params=params,timeout=4)
    response.raise_for_status()
    return response.json()


def snapshot(symbol,start,minute,accounts):
    cutoff = start+minute*60
    seen = quoted = up = down = fee = tu = td = None
    net = {}
    status = "feed error"
    try:
        with requests.Session() as session:
            slug = f"{symbol.lower()}-updown-5m-{start}"
            market = get(session,GAMMA+slug)
            if market["slug"]!=slug or market["closed"]:
                raise ValueError("Unavailable market")
            condition = market["conditionId"]
            tokens = dict(zip(json.loads(market["outcomes"]),json.loads(market["clobTokenIds"]),strict=True))
            net = observe(activity(session,condition),accounts,cutoff)
            seen = time.time()
            if seen>cutoff+15:
                status = "late feed"
            elif not net:
                status = "flat"
            else:
                status = "unusable quote"
                schedule = market.get("feeSchedule") or {}
                fee = 0 if market.get("feesEnabled") is False else float(schedule["rate"])
                if fee and schedule.get("exponent")!=1:
                    raise ValueError("Unknown fee formula")
                time.sleep(5)
                up,tu = ask(get(session,BOOK,token_id=tokens["Up"]),tokens["Up"],condition)
                down,td = ask(get(session,BOOK,token_id=tokens["Down"]),tokens["Down"],condition)
                quoted = time.time()
                if quoted>cutoff+30 or min(tu,td)<seen or max(tu,td)>quoted+2 or abs(tu-td)>5:
                    status = "stale quote"
                else:
                    status = "ok"
    except (requests.RequestException,ValueError,TypeError,KeyError) as exc:
        if status=="feed error":
            logging.warning("%s T%d %s",symbol,minute,type(exc).__name__)
    return (start,minute,symbol,seen,quoted,status,up,down,fee,tu,td),net


def run():
    now = time.time()
    start = candle(now)
    minute = int((now-start)//60)
    if now-start-minute*60>8 or shutil.disk_usage(DB.parent).free<8*1024**3:
        return
    db = connect(True)
    accounts = {a for a, in db.execute("""SELECT account FROM trials
                 WHERE minute=? AND opened<=? AND opened+2592000>?""",(minute,start,start))}
    db.close()
    if not accounts:
        return
    with ThreadPoolExecutor(max_workers=len(SYMBOLS)) as pool:
        snapshots = list(pool.map(lambda s:snapshot(s,start,minute,accounts),SYMBOLS))
    db = connect()
    with db:
        for check,net in snapshots:
            inserted = db.execute("INSERT OR IGNORE INTO checks VALUES (?,?,?,?,?,?,?,?,?,?,?)",check)
            if inserted.rowcount:
                db.executemany("INSERT INTO signals VALUES (?,?,?,?,?)",
                               [(*check[:3],a,v) for a,v in net.items()])
    print(minute,Counter(c[5] for c,_ in snapshots),sum(len(n) for _,n in snapshots),"signals")


if __name__=="__main__":
    run()
