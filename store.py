"""Shared time and storage conventions for the five-minute study."""
import os
from pathlib import Path
import sqlite3
import time

SYMBOLS = ("BTC", "ETH", "SOL", "XRP", "DOGE", "BNB", "HYPE")
DB = Path(os.getenv("OBS_DB", "study.sqlite")).resolve()


def candle(ts=None):
    return int(time.time() if ts is None else ts) // 300 * 300


def connect(readonly=False):
    if readonly:
        return sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True, timeout=15)
    db = sqlite3.connect(DB, timeout=15)
    # A read-only dashboard cannot recreate WAL sidecars between scheduled imports.
    db.execute("PRAGMA journal_mode=DELETE")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS markets (
          symbol TEXT, start INTEGER, winner TEXT, recorded INTEGER,
          PRIMARY KEY(symbol,start)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS prices (
          symbol TEXT, ts INTEGER, up REAL, down REAL,
          PRIMARY KEY(symbol,ts)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS candles (
          symbol TEXT, seconds INTEGER, ts INTEGER,
          low REAL, high REAL, open REAL, close REAL, volume REAL,
          PRIMARY KEY(symbol,seconds,ts)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS entries (
          symbol TEXT, start INTEGER, account TEXT, elapsed INTEGER,
          side TEXT, price REAL, both INTEGER,
          PRIMARY KEY(symbol,start,account)
        ) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS by_account ON entries(symbol,account,start);
    """)
    return db
