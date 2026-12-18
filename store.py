"""Shared time and storage conventions for the five-minute study."""
import os
from pathlib import Path
import sqlite3
import time

from positions import POINTS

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
        CREATE TABLE IF NOT EXISTS imports (
          symbol TEXT, start INTEGER, condition TEXT, source TEXT,
          reference REAL, final REAL, recorded INTEGER, fills INTEGER,
          PRIMARY KEY(symbol,start)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS fills (
          id INTEGER PRIMARY KEY, symbol TEXT, start INTEGER, ts INTEGER,
          account TEXT, action TEXT, side TEXT, price REAL, size REAL, tx BLOB
        );
        CREATE INDEX IF NOT EXISTS market_fills ON fills(symbol,start);
        CREATE TABLE IF NOT EXISTS directions (
          symbol TEXT, start INTEGER, account TEXT, elapsed INTEGER, side TEXT,
          bought_both INTEGER, sold INTEGER, correct INTEGER,
          PRIMARY KEY(symbol,start,account)
        ) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS direction_accounts ON directions(account);
        CREATE INDEX IF NOT EXISTS early_calls ON directions(account,symbol,correct)
          WHERE elapsed<0;
        CREATE TABLE IF NOT EXISTS net_positions (
          symbol TEXT, start INTEGER, account TEXT,
          t0 REAL, t1 REAL, t2 REAL, t3 REAL, t4 REAL,
          PRIMARY KEY(symbol,start,account)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS accuracy (
          account TEXT, symbol TEXT, correct INTEGER, total INTEGER,
          PRIMARY KEY(account,symbol)
        ) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS by_account ON entries(symbol,account,start);
    """)
    if "overall" not in {r[1] for r in db.execute("PRAGMA table_info(net_positions)")}:
        db.executescript("""
            BEGIN;
            ALTER TABLE net_positions ADD COLUMN overall REAL;
            ALTER TABLE net_positions ADD COLUMN reversals INTEGER;
            ALTER TABLE net_positions ADD COLUMN first_second INTEGER;
            DROP VIEW IF EXISTS checkpoint_accuracy;
            COMMIT;
        """)
    db.executescript("""
        CREATE INDEX IF NOT EXISTS net_accounts ON net_positions(account,symbol,start);
        CREATE TABLE IF NOT EXISTS accounts (
            account TEXT PRIMARY KEY, wallet TEXT UNIQUE, username TEXT,
            profile_url TEXT, first_qualified INTEGER
        );
        CREATE TABLE IF NOT EXISTS accounts_of_interest (
            account TEXT PRIMARY KEY, last_qualified INTEGER
        );
        CREATE TABLE IF NOT EXISTS account_sync (
            account TEXT PRIMARY KEY, synced INTEGER, complete INTEGER DEFAULT 0,
            history_cursor TEXT, history_tail TEXT, recent_cursor TEXT, recent_tail TEXT,
            recent_start INTEGER, error TEXT
        );
        CREATE TABLE IF NOT EXISTS account_activity (
            account TEXT, ts INTEGER, event BLOB, occurrence INTEGER,
            kind TEXT, condition TEXT, token TEXT, outcome TEXT, action TEXT,
            size TEXT, usdc TEXT, price TEXT, tx TEXT, slug TEXT,
            PRIMARY KEY(account,ts,event,occurrence)
        ) WITHOUT ROWID;
    """)
    db.executescript(Path(__file__).with_name("research.sql").read_text(encoding="utf-8"))
    columns = {row[1] for row in db.execute("PRAGMA table_xinfo(accuracy)")}
    for point in POINTS:
        if point not in columns:
            db.execute(f"ALTER TABLE accuracy ADD COLUMN {point}_correct INTEGER DEFAULT 0")
            db.execute(f"ALTER TABLE accuracy ADD COLUMN {point}_total INTEGER DEFAULT 0")
            db.execute(f"""ALTER TABLE accuracy ADD COLUMN {point} REAL AS
                           (round(100.0*{point}_correct/nullif({point}_total,0),2))""")
    # SQLite Web hides generated columns in tables. Expose them together in a view.
    db.execute("""CREATE VIEW IF NOT EXISTS checkpoint_accuracy AS
                  SELECT account,symbol,t0,t1,t2,t3,t4,overall,
                         t0_total,t1_total,t2_total,t3_total,t4_total,overall_total FROM accuracy""")
    return db
