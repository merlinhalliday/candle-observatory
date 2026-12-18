"""Observed Up minus Down shares just before each minute boundary."""
from collections import defaultdict
from itertools import accumulate

POINTS = ("t0", "t1", "t2", "t3", "t4", "overall")


def positions(trades, start):
    # Combine simultaneous changes before counting a reversal.
    changes = defaultdict(lambda: defaultdict(int))
    for ts, account, action, side, size in trades:
        if ts >= start + 300:
            continue
        shares = round(size * 1_000_000)
        if action == "SELL":
            shares = -shares
        if side == "Down":
            shares = -shares
        changes[account][ts - start] += shares

    for account, events in changes.items():
        minutes = [0] * 5
        exposure = balance = previous = reversals = 0
        for second, delta in sorted(events.items()):
            minute = max(0, second // 60 + 1)
            if minute < 5:
                minutes[minute] += delta
            # Every change contributes for the time remaining in the window.
            exposure += delta * (300 - max(0, second))
            balance += delta
            if second >= 0 and balance * previous < 0:
                reversals += 1
            if balance or second < 0:
                previous = balance
        checkpoints = tuple(n / 1_000_000 for n in accumulate(minutes))
        yield account, (*checkpoints, exposure / 1_000_000), reversals, min(events)


counts = [f"{point}_{field}" for point in POINTS for field in ("correct", "total")]
# Only internal column names enter the SQL. Values are bound below.
upsert = f"""
    INSERT INTO accuracy(account,symbol,correct,total,{','.join(counts)})
    VALUES (?,?,0,0,{','.join('?' for _ in counts)})
    ON CONFLICT(account,symbol) DO UPDATE SET
    {','.join(f'{c}={c}+excluded.{c}' for c in counts)}
"""


def score_market(db, symbol, start, winner):
    trades = db.execute("""SELECT ts,account,action,side,size FROM fills
                           WHERE symbol=? AND start=?""", (symbol, start))
    snapshots = []
    scores = []
    for account, values, reversals, first_second in positions(trades, start):
        snapshots.append((symbol, start, account, *values, reversals, first_second))
        if not any(values):
            continue
        row = [account, symbol]
        for value in values:
            correct = value > 0 if winner == "Up" else value < 0
            row.extend((correct, value != 0))
        scores.append(row)
    db.executemany("INSERT INTO net_positions VALUES (?,?,?,?,?,?,?,?,?,?,?)", snapshots)
    db.executemany(upsert, scores)


def rebuild(db):
    # Recompute all checkpoints together, preserving first-buy counts.
    with db:
        db.execute("DELETE FROM net_positions")
        db.execute("DELETE FROM accuracy WHERE total=0")
        db.execute("UPDATE accuracy SET " + ",".join(f"{c}=0" for c in counts))
        markets = db.execute("""SELECT symbol,start,winner FROM imports
                                JOIN markets USING(symbol,start)""")
        for symbol, start, winner in markets:
            score_market(db, symbol, start, winner)


if __name__ == "__main__":
    from store import connect
    rebuild(connect())
