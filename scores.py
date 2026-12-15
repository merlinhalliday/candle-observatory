"""One observation per public account, asset and five-minute window."""
from collections import Counter, defaultdict
from decimal import Decimal
from hashlib import sha256
import logging
import sys
import time

import requests
from store import SYMBOLS, candle, connect, metadata


def activity(condition, start):
    # The upstream cache can hold the first page for several minutes. Use a
    # separate page size per polling interval, then follow its cursor unchanged.
    limit = 900 + int(time.time() // 25) % 100
    params = {"condition": condition, "limit": limit, "taker_only": "false"}
    for _ in range(30):
        response = requests.get("https://data-api.polymarket.com/v2/trades", params=params, timeout=12)
        response.raise_for_status()
        if int(response.headers.get("Age", 0)) > 45 and time.time() < start + 600:
            raise ValueError("Stale activity page")
        page = response.json()
        for row in page["data"]:
            if row["condition_id"].lower() != condition.lower():
                raise ValueError("Wrong market")
            if start - 300 <= row["timestamp"] < start:
                yield row
        cursor = page["pagination"]["next_cursor"]
        if not cursor or any(r["timestamp"] < start - 300 for r in page["data"]):
            return
        if cursor == params.get("cursor"):
            break
        params["cursor"] = cursor
    raise ValueError("Incomplete activity window")


def votes(rows):
    balances = defaultdict(Counter)
    for row in rows:
        account = sha256(row["proxy_wallet"].lower().encode()).hexdigest()
        sign = {"BUY": 1, "SELL": -1}[row["side"]]
        balances[account][row["outcome"]] += sign * Decimal(str(row["size"]))
    result = {}
    for account, sides in balances.items():
        up, down = max(0, sides["Up"]), max(0, sides["Down"])
        if up != down:
            result[account] = "Up" if up > down else "Down"
    return result


def consensus(up, down):
    if up + down < 2:
        return "Too few votes"
    if up and down:
        return "Split"
    return "Up" if up else "Down"


def record(db, symbol, start, choices, preview):
    key = (symbol, start)
    with db:
        db.execute("INSERT OR IGNORE INTO rounds(symbol,start,phase) VALUES (?,?,'open')", key)
        phase, = db.execute("SELECT phase FROM rounds WHERE symbol=? AND start=?", key).fetchone()
        if phase != "open":
            return
        if preview:
            eligible = db.execute("""SELECT account FROM scores WHERE symbol=?
                                    AND total>=25 AND correct*100>=55*total""", (symbol,))
            counts = Counter(choices.get(a) for a, in eligible)
            now = int(time.time())
            if now >= start:
                return
            db.execute("""UPDATE rounds SET observed=?,up=?,down=? WHERE symbol=? AND start=?""",
                       (now, counts["Up"], counts["Down"], *key))
        else:
            db.execute("UPDATE rounds SET phase='final' WHERE symbol=? AND start=?", key)
        db.execute("DELETE FROM ballots WHERE symbol=? AND start=?", key)
        db.executemany("INSERT INTO ballots VALUES (?,?,?,?)",
                       [(*key, a, side) for a, side in choices.items()])


def resolve(db, symbol, start, winner):
    if winner not in ("Up", "Down"):
        return
    with db:
        changed = db.execute("""UPDATE rounds SET settled=?,winner=?,phase='closed'
                             WHERE symbol=? AND start=? AND phase='final'""",
                             (int(time.time()), winner, symbol, start))
        if changed.rowcount:
            db.execute("""INSERT INTO scores
                          SELECT symbol,account,vote=?,1 FROM ballots WHERE symbol=? AND start=?
                          ON CONFLICT(symbol,account) DO UPDATE SET
                          correct=correct+excluded.correct,total=total+1""", (winner, symbol, start))


def update(db, symbol, start, preview=False):
    try:
        condition, _, winner = metadata(symbol, start)
        row = db.execute("SELECT phase FROM rounds WHERE symbol=? AND start=?", (symbol, start)).fetchone()
        if not row or row[0] == "open":
            record(db, symbol, start, votes(activity(condition, start)), preview)
        if not preview:
            resolve(db, symbol, start, winner)
    except (requests.RequestException, ValueError, KeyError) as exc:
        logging.warning("%s %s: %s", symbol, start, exc)


def follow(db):
    while True:
        current = candle()
        for symbol in SYMBOLS:
            update(db, symbol, current + 300, preview=True)
        pending = db.execute("""SELECT symbol,start FROM rounds
                              WHERE (phase='open' AND start<=?) OR (phase='final' AND start<=?)
                              ORDER BY start DESC LIMIT 35""", (time.time()-300, current-300)).fetchall()
        for symbol, start in pending:
            update(db, symbol, start)
        time.sleep(25)


if __name__ == "__main__":
    db = connect()
    if len(sys.argv) == 2:
        end = candle()
        for start in range(end - 300 * int(sys.argv[1]), end, 300):
            for symbol in SYMBOLS:
                update(db, symbol, start)
                time.sleep(.3)
            print("Processed", start)
    else:
        follow(db)
