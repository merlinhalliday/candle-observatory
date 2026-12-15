"""All timestamps are UTC epoch seconds. One row per sampled second, then per candle."""
import json
import os
from pathlib import Path
import sqlite3
import time

import requests
import zstandard as zstd

SYMBOLS = ("BTC", "ETH", "SOL", "XRP", "DOGE", "BNB", "HYPE")
DB = Path(os.getenv("OBS_DB", "history.sqlite")).resolve()


def candle(ts=None):
    return int(time.time() if ts is None else ts) // 300 * 300


def metadata(symbol, start):
    slug = f"{symbol.lower()}-updown-5m-{start}"
    response = requests.get("https://gamma-api.polymarket.com/markets/slug/" + slug, timeout=8)
    response.raise_for_status()
    info = response.json()
    names = json.loads(info["outcomes"])
    if info["slug"] != slug or set(names) != {"Up", "Down"}:
        raise ValueError("Unexpected market")
    tokens = dict(zip(names, json.loads(info["clobTokenIds"]), strict=True))
    prices = list(map(float, json.loads(info["outcomePrices"])))
    winner = names[prices.index(1)] if info["closed"] and sorted(prices) == [0, 1] else None
    return info["conditionId"], tokens, winner


def connect(readonly=False):
    if readonly:
        return sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True, timeout=10)
    db = sqlite3.connect(DB, timeout=10)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS samples (
          symbol TEXT, ts INTEGER, payload TEXT, PRIMARY KEY(symbol,ts)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS archive (
          symbol TEXT, start INTEGER, payload BLOB, PRIMARY KEY(symbol,start)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS ballots (
          symbol TEXT, start INTEGER, account TEXT, vote TEXT,
          PRIMARY KEY(symbol,start,account)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS rounds (
          symbol TEXT, start INTEGER, observed INTEGER, phase TEXT,
          up INTEGER, down INTEGER, winner TEXT, settled INTEGER,
          PRIMARY KEY(symbol,start)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS scores (
          symbol TEXT, account TEXT, correct INTEGER, total INTEGER,
          PRIMARY KEY(symbol,account)
        ) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS rankings ON scores(symbol,total);
    """)
    return db


def compress(db, before):
    # The archive insert and raw deletion commit together, including after a restart.
    rows = db.execute("SELECT symbol,min(ts) FROM samples WHERE ts<? GROUP BY symbol", (before,))
    for symbol, ts in rows.fetchall():
        start = candle(ts)
        params = (symbol, start, start + 300)
        where = " WHERE symbol=? AND ts>=? AND ts<?"
        with db:
            batch = db.execute("SELECT ts,payload FROM samples" + where + " ORDER BY ts", params)
            data = [[t, json.loads(payload)] for t, payload in batch]
            blob = zstd.ZstdCompressor(level=6).compress(json.dumps(data, separators=(',', ':')).encode())
            db.execute("INSERT INTO archive VALUES (?,?,?)", (symbol, start, blob))
            db.execute("DELETE FROM samples" + where, params)


def history(db, symbol, start, end):
    blocks = db.execute("SELECT payload FROM archive WHERE symbol=? AND start>=? AND start<? ORDER BY start",
                        (symbol, candle(start), end))
    records = {}
    for (blob,) in blocks:
        for ts, books in json.loads(zstd.ZstdDecompressor().decompress(blob)):
            if start <= ts < end:
                records[ts] = books
    for ts, payload in db.execute("SELECT ts,payload FROM samples WHERE symbol=? AND ts>=? AND ts<?",
                                  (symbol, start, end)):
        records[ts] = json.loads(payload)
    return records
