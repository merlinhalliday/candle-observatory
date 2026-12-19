"""Historical nomination only. A new round is locked before any observations."""
from collections import defaultdict
from math import sqrt

DAY = 86400
ROUND = 30 * DAY


def screen(db, now):
    # Group simultaneous crypto markets into one decision window per account.
    prices = {(s,t):(u,d) for s,t,u,d in db.execute(
        "SELECT * FROM prices WHERE ts>=? AND up IS NOT NULL AND down IS NOT NULL",
        (now-14*DAY,))}
    totals = defaultdict(lambda:[0,0,0,0.,0.,set()])
    chunk = 3*3600
    for lo in range(now-14*DAY,now,chunk):
        groups = defaultdict(lambda:[0,0,0.])
        rows = db.execute("""SELECT n.symbol,n.start,n.account,winner,t0,t1,t2,t3,t4
            FROM markets m CROSS JOIN net_positions n USING(symbol,start)
            WHERE m.start>=? AND m.start<? AND m.start+300<=?""",(lo,lo+chunk,now)).fetchall()
        for symbol,start,account,winner,*values in rows:
            for minute,net in enumerate(values):
                quote = prices.get((symbol,start+minute*60))
                if not net or not quote:
                    continue
                price = quote[0 if net>0 else 1]
                if not 0.1<=price<=0.9:
                    continue
                hit = (net>0)==(winner=="Up")
                row = groups[account,minute,start]
                row[0] += 1
                row[1] += hit
                row[2] += hit-price
        for (account,minute,start),(calls,hits,edge) in groups.items():
            stats = totals[account,minute]
            stats[0] += 1
            stats[1] += calls
            stats[2] += hits
            stats[3] += edge/calls
            stats[4] += (edge/calls)**2
            stats[5].add(start//DAY)
    ranked = []
    for (account,minute),(windows,calls,hits,total,squares,days) in totals.items():
        if windows<100 or len(days)<3:
            continue
        mean = total/windows
        # Penalise noisy samples. This is a ranking heuristic, never a test.
        score = mean - 2*sqrt(max(0,squares/windows-mean**2)/windows)
        ranked.append((account,minute,windows,calls,len(days),round(100*hits/calls,2),
                       round(100*mean,3),round(100*score,3),now))
    ranked.sort(key=lambda r:(-r[7],-r[2],r[0],r[1]))
    with db:
        db.execute("DELETE FROM shortlist")
        db.executemany("INSERT INTO shortlist VALUES (?,?,?,?,?,?,?,?,?)",ranked[:100])
    return ranked


def freeze(db, anchors, now):
    previous = db.execute("SELECT max(opened) FROM trials").fetchone()[0]
    if previous is not None and now<previous+ROUND:
        return
    accounts = set(anchors)
    for account,score in db.execute("SELECT account,max(score) FROM shortlist GROUP BY account ORDER BY 2 DESC,1"):
        if len(accounts)>=10 or score<=0:
            break
        accounts.add(account)
    opened = (now//300+1)*300
    with db:
        db.executemany("INSERT INTO trials VALUES (?,?,?)",
                       [(opened,a,m) for a in accounts for m in range(5)])
    print(len(accounts),"accounts locked for 30 days from",opened)
