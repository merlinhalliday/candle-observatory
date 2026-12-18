"""Collect closed five-minute markets in batches, using only public GET requests."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import logging
import shutil
import sys
import time

import requests
from positions import score_market
from store import DB, SYMBOLS, candle, connect

DATA = "https://data-api.polymarket.com/v2"
GAMMA = "https://gamma-api.polymarket.com/markets/slug/"
COINBASE = "https://api.exchange.coinbase.com/products/"


def fetch(session, url, **params):
    # One quick retry for dropped connections. The next timer handles longer outages.
    try:
        response = session.get(url, params=params, timeout=15)
        if response.status_code not in (502, 503, 504):
            response.raise_for_status()
            return response.json()
    except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError):
        pass
    time.sleep(1)
    response = session.get(url, params=params, timeout=15)
    response.raise_for_status()
    return response.json()


def outcome(session, symbol, start):
    slug = f"{symbol.lower()}-updown-5m-{start}"
    info = fetch(session, GAMMA + slug)
    names = json.loads(info["outcomes"])
    prices = list(map(float, json.loads(info["outcomePrices"])))
    if info["slug"] != slug or set(names) != {"Up", "Down"}:
        raise ValueError("Wrong market")
    if not info["closed"] or sorted(prices) != [0, 1]:
        return None
    tokens = dict(zip(names, json.loads(info["clobTokenIds"]), strict=True))
    meta = (info.get("events") or [{}])[0].get("eventMetadata") or {}
    refs = (info.get("resolutionSource"), meta.get("priceToBeat"), meta.get("finalPrice"))
    return info["conditionId"], tokens, names[prices.index(1)], refs


def minute_prices(session, token, start):
    result = fetch(session, DATA + "/prices-history", token_id=token,
                   start=start, end=start+300, bucket_seconds=60)
    # Final resolution ticks can appear alongside the minute buckets.
    return {row["timestamp"]: row["price"] for row in result["data"]
            if row["resolution_seconds"] == 60 and start <= row["timestamp"] < start+300}


def activity(session, condition):
    params = dict(condition=condition, limit=1000, taker_only="false")
    for _ in range(50):
        page = fetch(session, DATA + "/trades", **params)
        for row in page["data"]:
            if row["condition_id"].lower() != condition.lower():
                raise ValueError("Unexpected condition")
            yield row
        pagination = page["pagination"]
        cursor = pagination["next_cursor"]
        if not cursor and not pagination.get("has_more"):
            return
        if not cursor or cursor == params.get("cursor"):
            break
        params["cursor"] = cursor
    raise ValueError("Incomplete activity history")


def first_entries(rows, start):
    # The feed has second precision. Combine simultaneous fills on the same side.
    first = {}
    sides = {}
    for row in rows:
        wallet = row["proxy_wallet"].lower()
        side, ts = row["outcome"], row["timestamp"]
        price, size = float(row["price"]), float(row["size"])
        if not wallet or side not in ("Up", "Down") or not 0 <= price <= 1 or size <= 0:
            continue
        sides.setdefault(wallet, set()).add(side)
        if wallet not in first or ts < first[wallet][0]:
            first[wallet] = (ts, {})
        earliest, fills = first[wallet]
        if ts == earliest:
            cost, shares = fills.get(side, (0, 0))
            fills[side] = cost + price*size, shares + size

    for wallet, (ts, fills) in first.items():
        if len(fills) != 1:
            continue
        side, (cost, shares) = next(iter(fills.items()))
        account = sha256(wallet.encode()).hexdigest()[:16]
        yield account, ts-start, side, cost/shares, int(len(sides[wallet]) > 1)


def coinbase(session, db, symbol, lower, end):
    for seconds in (60, 300):
        saved = {t for t, in db.execute("""SELECT ts FROM candles
                 WHERE symbol=? AND seconds=? AND ts>=? AND ts<?""", (symbol, seconds, lower, end))}
        missing = [ts for ts in range(lower, end, seconds) if ts not in saved]
        while missing:
            start = missing[0]
            stop = min(start+290*seconds, missing[-1]+seconds)
            rows = fetch(session, COINBASE + symbol + "-USD/candles",
                         granularity=seconds, start=start, end=stop)
            with db:
                db.executemany("INSERT OR IGNORE INTO candles VALUES (?,?,?,?,?,?,?,?)",
                               [(symbol, seconds, *r) for r in rows if start <= r[0] < stop])
            missing = [ts for ts in missing if ts >= stop]
            time.sleep(.35)


def identity(row):
    wallet = row["proxy_wallet"].lower()
    account = sha256(wallet.encode()).hexdigest()[:16]
    return account, wallet, row.get("name") or row.get("pseudonym")


def save_accounts(db, identities):
    db.executemany("""INSERT INTO accounts(account,wallet,username,profile_url)
                      VALUES (?,?,?,?)
                      ON CONFLICT(account) DO UPDATE SET wallet=excluded.wallet,
                      username=coalesce(excluded.username,accounts.username),
                      profile_url=excluded.profile_url
                      WHERE accounts.wallet IS NULL OR accounts.wallet=excluded.wallet""",
                   [(a,w,n,"https://polymarket.com/profile/"+w) for a,w,n in identities])


def save_market(session, db, symbol, start):
    market = outcome(session, symbol, start)
    if not market:
        return
    condition, tokens, winner, refs = market
    key = (symbol, start)
    previous = db.execute("SELECT winner FROM markets WHERE symbol=? AND start=?", key).fetchone()
    if previous and previous[0] != winner:
        raise ValueError("Published outcome changed")
    if not previous:
        up = minute_prices(session, tokens["Up"], start)
        down = minute_prices(session, tokens["Down"], start)

    identities = set()
    fills = []
    buys = []
    sold = set()
    for row in activity(session, condition):
        ts = row["timestamp"]
        person = identity(row)
        identities.add(person)
        account = person[0]
        tx = bytes.fromhex(row["transaction_hash"].removeprefix("0x"))
        fills.append((*key, ts, account, row["side"], row["outcome"], row["price"], row["size"], tx))
        # Keep late reports for inspection. Never let post-close observations vote.
        if ts < start+300:
            if row["side"] == "BUY":
                buys.append(row)
            elif row["side"] == "SELL":
                sold.add(account)

    calls = [(*key, a, delay, side, both, int(a in sold), int(side==winner))
             for a,delay,side,_,both in first_entries(buys,start)]
    now = int(time.time())
    with db:
        inserted = db.execute("INSERT OR IGNORE INTO imports VALUES (?,?,?,?,?,?,?,?)",
                              (*key,condition,*refs,now,len(fills)))
        if not inserted.rowcount:
            return
        if not previous:
            db.execute("INSERT INTO markets VALUES (?,?,?,?)", (*key,winner,now))
            db.executemany("INSERT INTO prices VALUES (?,?,?,?)",
                           [(symbol,t,up.get(t),down.get(t)) for t in range(start,start+300,60)])
            # Preserve the published in-window study separately.
            entries = first_entries((r for r in buys if r["timestamp"]>=start),start)
            db.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?,?)",
                           [(*key,*row) for row in entries])
        save_accounts(db, identities)
        db.executemany("""INSERT INTO fills(symbol,start,ts,account,action,side,price,size,tx)
                          VALUES (?,?,?,?,?,?,?,?,?)""", fills)
        db.executemany("INSERT INTO directions VALUES (?,?,?,?,?,?,?,?)", calls)
        db.execute("""INSERT INTO accuracy(account,symbol,correct,total)
                      SELECT account,symbol,correct,1 FROM directions WHERE symbol=? AND start=?
                      ON CONFLICT(account,symbol) DO UPDATE SET
                      correct=accuracy.correct+excluded.correct,total=accuracy.total+1""", key)
        score_market(db, symbol, start, winner)


def update(symbol, lower, end):
    db = connect()
    # Resume at the last saved market even after downtime exceeds the normal lookback.
    latest, = db.execute("SELECT max(start) FROM markets WHERE symbol=?", (symbol,)).fetchone()
    if latest is not None and latest < lower:
        lower = latest
    with requests.Session() as session:
        try:
            coinbase(session, db, symbol, lower, end)
        except (requests.RequestException, ValueError) as exc:
            logging.warning("%s candles: %s", symbol, exc)
        saved = {t for t, in db.execute("SELECT start FROM imports WHERE symbol=? AND start>=?",
                                        (symbol, lower))}
        for start in range(end-300, lower-1, -300):
            if start in saved:
                continue
            if shutil.disk_usage(DB.parent).free < 8 * 1024**3:
                raise RuntimeError("Disk reserve reached")
            try:
                save_market(session, db, symbol, start)
            except (requests.RequestException, ValueError, KeyError) as exc:
                logging.warning("%s %s: %s", symbol, start, exc)
    db.close()


def refresh(hours):
    if shutil.disk_usage(DB.parent).free < 8 * 1024**3:
        raise RuntimeError("Disk reserve reached")
    # Give public activity time to arrive. Retry unresolved markets on later runs.
    end = candle() - 600
    connect().close()
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [pool.submit(update, s, end-hours*3600, end) for s in SYMBOLS]
        for job in jobs:
            job.result()


if __name__ == "__main__":
    refresh(int(sys.argv[1]) if len(sys.argv) > 1 else 24)
