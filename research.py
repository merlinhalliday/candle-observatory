"""Daily private comparisons. Never feed future outcomes back into selection."""
from collections import defaultdict
from math import sqrt

DAY = 86400


def interval(hits, n):
    if not n:
        return None, None
    p = hits / n
    z = 1.96
    centre = p + z*z/(2*n)
    margin = z * sqrt((p*(1-p) + z*z/(4*n))/n)
    return tuple(round(100*x/(1+z*z/n), 2) for x in (centre-margin, centre+margin))


def compare(db, now):
    # Cache market totals once. These markets are immutable after import.
    for symbol, in db.execute("SELECT DISTINCT symbol FROM imports").fetchall():
        rows = db.execute("""SELECT n.symbol,n.start,
                sum(t0!=0),sum(t0!=0 AND (t0>0)=(winner='Up')),
                sum(overall!=0),sum(overall!=0 AND (overall>0)=(winner='Up'))
            FROM net_positions n JOIN markets USING(symbol,start)
            WHERE n.symbol=? AND NOT EXISTS
                (SELECT 1 FROM peers p WHERE p.symbol=n.symbol AND p.start=n.start)
            GROUP BY n.symbol,n.start""", (symbol,)).fetchall()
        with db:
            db.executemany("INSERT OR IGNORE INTO peers VALUES (?,?,?,?,?,?)",rows)

    accounts = db.execute("SELECT account,first_qualified FROM accounts WHERE first_qualified IS NOT NULL")
    samples = []
    for account, first in accounts.fetchall():
        groups = defaultdict(lambda: [0,0,0,0])
        rows = db.execute("""SELECT n.symbol,n.start,winner,t0,overall,p.t0_n,p.t0_hits,
                             p.overall_n,p.overall_hits,i.recorded
            FROM net_positions n JOIN markets USING(symbol,start) JOIN peers p USING(symbol,start)
            JOIN imports i USING(symbol,start) WHERE n.account=? AND n.start+300<=?""",
            (account, now))
        for symbol,start,winner,t0,overall,n0,h0,n,h,recorded in rows:
            if start < first:
                if start+300 > first or recorded > first:
                    continue
                periods = [0]
            else:
                periods = [d for d in (7,14,30) if start < first+d*DAY]
            for metric,value,total,hits in (("t0",t0,n0,h0),("overall",overall,n,h)):
                if not value:
                    continue
                hit = int((value>0)==(winner=="Up"))
                for days in periods:
                    for asset in (symbol,"All"):
                        stats = groups[asset,metric,days]
                        stats[0] += 1
                        stats[1] += hit
                        if total>1:
                            stats[2] += (hits-hit)/(total-1)
                            stats[3] += 1
        for asset,metric in sorted({(a,m) for a,m,_ in groups}):
            for days in (0,7,14,30):
                calls,hits,peer_sum,matched = groups[asset,metric,days]
                samples.append((account,asset,metric,days,now,first+days*DAY<=now,
                                calls,hits,*interval(hits,calls),matched,
                                round(100*peer_sum/matched,2) if matched else None))
    with db:
        db.execute("DELETE FROM samples")
        db.executemany("INSERT INTO samples VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",samples)
