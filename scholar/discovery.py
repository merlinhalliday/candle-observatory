"""Daily discovery snapshot. Historical marks cannot establish attainable returns."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import sqlite3
from statistics import mean

DAY = 86400


def describe(rows):
    """One vote per opening across assets, then equal weight per active UTC day."""
    windows = defaultdict(list)
    assets = Counter()
    missing = extreme = 0
    for symbol, start, position, winner, up, down in rows:
        if not position:
            continue
        if up is None or down is None:
            missing += 1
            continue
        if not (0 < up < 1 and 0 < down < 1):
            extreme += 1
            continue
        price, other = (up, down) if position > 0 else (down, up)
        hit = int((position > 0) == (winner == "Up"))
        windows[start].append((hit, hit - price, int(price < other), int(price == other)))
        assets[symbol] += 1

    result = dict(windows=len(windows), missing_marks=missing, extreme_marks=extreme,
                  asset_calls=dict(assets))
    if not windows:
        return result

    days = defaultdict(list)
    for start, observations in windows.items():
        days[start // DAY].append(tuple(map(mean, zip(*observations))))
    daily = [tuple(map(mean, zip(*group))) for group in days.values()]
    hit, residual, oppose, ties = map(mean, zip(*daily))
    cents = [100 * row[1] for row in daily]
    result.update(active_days=len(days), last_open=max(windows),
                  largest_day_windows=max(map(len, days.values())),
                  accuracy_pct=round(100 * hit, 2), against_favourite_pct=round(100 * oppose, 2),
                  equal_marks_pct=round(100 * ties, 2), gross_mark_gap_c=round(100 * residual, 3),
                  positive_days=sum(x > 0 for x in cents),
                  without_best_day_c=round(mean(sorted(cents)[:-1]), 3) if len(days) > 1 else None)
    return result


def snapshot(db):
    candidates = db.execute("""SELECT account,minute,updated FROM shortlist
                               ORDER BY score DESC,account,minute""").fetchall()
    if not candidates or len({row[2] for row in candidates}) != 1:
        raise ValueError("Expected one complete shortlist vintage")
    cutoff = candidates[0][2]
    prior = {row[0] for row in db.execute("SELECT DISTINCT account FROM trials")}
    symbols = [row[0] for row in db.execute("SELECT DISTINCT symbol FROM markets")]
    profiles = []
    for account, minute, _ in candidates:
        if minute not in range(5):
            raise ValueError("Unknown checkpoint")
        # Use all three index columns and release each read before processing it.
        query = """SELECT n.symbol,n.start,
            CASE ? WHEN 0 THEN t0 WHEN 1 THEN t1 WHEN 2 THEN t2 WHEN 3 THEN t3 ELSE t4 END,
            m.winner,p.up,p.down
            FROM net_positions n INDEXED BY net_accounts
            CROSS JOIN markets m USING(symbol,start)
            LEFT JOIN prices p ON p.symbol=n.symbol AND p.ts=n.start+60*?
            WHERE n.account=? AND n.symbol=? AND n.start BETWEEN ? AND ?
              AND m.recorded<=? AND m.winner IN ('Up','Down')"""
        rows = []
        for symbol in symbols:
            rows.extend(db.execute(query, (minute, minute, account, symbol,
                                           cutoff-14*DAY, cutoff-300, cutoff)).fetchall())
        profiles.append(dict(account=account, minute=minute, in_trials=account in prior,
                             **describe(rows)))
    return dict(stage="discovery only", cutoff_utc=datetime.fromtimestamp(cutoff, timezone.utc).isoformat(),
                distinct_accounts=len({row[0] for row in candidates}), profiles=profiles)


if __name__ == "__main__":
    db = sqlite3.connect("file:/opt/scholar/study.sqlite?mode=ro", uri=True)
    print(json.dumps(snapshot(db), allow_nan=False))
