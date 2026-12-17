"""A historical explorer. Each request uses the last completed market import."""
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from threading import Lock
import time
import sqlite3

from flask import Flask, abort, jsonify, render_template, request, send_file
import plotly
from store import SYMBOLS, connect

server = Flask(__name__, static_folder="assets", static_url_path="/observatory/assets")
lock = Lock()


@server.get("/observatory/")
def home():
    return render_template("index.html", symbols=SYMBOLS)


@server.get("/observatory/plotly.js")
def plotly_js():
    path = Path(plotly.__file__).parent / "package_data/plotly.min.js"
    return send_file(path, max_age=86400)


@server.get("/observatory/health")
def health():
    with closing(connect(True)) as db:
        last = dict(db.execute("SELECT symbol,max(start) FROM markets GROUP BY symbol"))
    ok = all(time.time() - last.get(s, 0) < 3600 for s in SYMBOLS)
    return {"latest_resolved": last}, 200 if ok else 503


def asset():
    symbol = request.args.get("symbol", "BTC")
    if symbol not in SYMBOLS:
        abort(400)
    return symbol


@lru_cache(maxsize=10)
def rankings(symbol, hours, single, revision):
    # Cache one table across visitors. Page changes and sorting reuse these totals.
    end, recorded, _ = revision
    lower = end + 300 - hours*3600
    with closing(connect(True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        markets = db.execute("""SELECT count(*),min(start),sum(EXISTS (
                                SELECT 1 FROM entries e WHERE e.symbol=m.symbol AND e.start=m.start
                            )) FROM markets m
                            WHERE symbol=? AND start BETWEEN ? AND ? AND recorded<=?""",
                            (symbol, lower, end, recorded)).fetchone()
        rows = db.execute("""SELECT account, count(*) AS n, sum(side=winner) AS wins,
                          avg(price) AS price, avg(elapsed) AS elapsed, sum(both) AS both,
                          sum((side=winner)-price) AS score,
                          sum(start<?) AS early_n,
                          sum(CASE WHEN start<? THEN (side=winner)-price ELSE 0 END) AS early
                          FROM entries JOIN markets USING(symbol,start)
                          WHERE symbol=? AND start BETWEEN ? AND ? AND recorded<=? AND both<=?
                          GROUP BY account""", (lower+hours*1800,lower+hours*1800,symbol,lower,end,recorded,0 if single else 1))
        return markets[0], markets[1], markets[2], [dict(row) for row in rows]


@server.get("/observatory/board")
def board():
    symbol = asset()
    hours = request.args.get("hours",24,type=int)
    limit = request.args.get("minimum",25,type=int)
    single = request.args.get("single") == "1"
    order = request.args.get("order","score")
    page = max(0,request.args.get("page",0,type=int))
    if hours not in (6,24,168,720) or limit not in (1,5,25,100):
        abort(400)
    keys = {"score": lambda r:r["score"], "rate":lambda r:r["wins"]/r["n"],
            "early":lambda r:r["early"], "count":lambda r:r["n"], "mean":lambda r:r["score"]/r["n"]}
    if order not in keys:
        abort(400)
    with closing(connect(True)) as db:
        cutoff = 1797344700+86400 if request.args.get("example")=="1" else int(time.time())
        revision = db.execute("""SELECT max(start),max(recorded),count(*) FROM markets
                                WHERE symbol=? AND start<?""", (symbol,cutoff)).fetchone()
    end, recorded, _ = revision
    if end is None:
        return jsonify(rows=[], total=0, markets=0)
    with lock:
        markets, first, observed, accounts = rankings(symbol,hours,single,revision)
    sample = "early_n" if order=="early" else "n"
    ranked = [r for r in accounts if r[sample] >= limit]
    ranked.sort(key=lambda r:(-keys[order](r), -r[sample], r["account"]))
    top = ranked[:10]
    return jsonify(rows=ranked[page*6:page*6+6], total=len(ranked), markets=markets, observed=observed,
                   first=first, end=end+300, split=end+300-hours*1800, recorded=recorded, accounts=len(accounts),
                   early=sum(r["early"] for r in top), late=sum(r["score"]-r["early"] for r in top),
                   positive=sum(r["score"]>r["early"] for r in top))


@server.get("/observatory/account")
def account():
    symbol = asset()
    key = request.args.get("id","")
    lower = request.args.get("first",0,type=int)
    end = request.args.get("end",0,type=int)
    recorded = request.args.get("recorded",0,type=int)
    single = request.args.get("single") == "1"
    if not (len(key)==16 and 0 < lower < end <= time.time() and end-lower<=30*86400
            and 0 < recorded <= time.time()+60):
        abort(400)
    with closing(connect(True)) as db:
        rows = db.execute("""SELECT start,side,price,elapsed,winner,both
                          FROM entries JOIN markets USING(symbol,start)
                          WHERE symbol=? AND account=? AND start>=? AND start<?
                          AND recorded<=? AND both<=? ORDER BY start""",
                          (symbol,key,lower,end,recorded,0 if single else 1))
        return jsonify(rows.fetchall())


@server.get("/observatory/market")
def market():
    symbol = asset()
    start = request.args.get("start",0,type=int)
    if not 0 < start < time.time():
        abort(400)
    with closing(connect(True)) as db:
        rows = db.execute("""SELECT p.ts,p.up,p.down,c.open,c.close FROM prices p
                          LEFT JOIN candles c ON c.symbol=p.symbol AND c.ts=p.ts AND c.seconds=60
                          WHERE p.symbol=? AND p.ts>=? AND p.ts<? ORDER BY p.ts""",
                          (symbol,start,start+300)).fetchall()
        bar = db.execute("""SELECT open,high,low,close,volume FROM candles
                           WHERE symbol=? AND seconds=300 AND ts=?""", (symbol,start)).fetchone()
        return jsonify(minutes=rows, candle=bar)
