"""Evaluate a precommitted 30-day paper trial, with no tuning on its outcomes."""
from collections import defaultdict
from math import comb
from statistics import mean
import time

from screen import DAY, ROUND
from store import connect, SYMBOLS


def sign_test(values):
    # Exact one-sided test on non-tied DAY signs, not individual fills.
    signs = [v>0 for v in values if abs(v)>1e-10]
    n = len(signs)
    return sum(comb(n,k) for k in range(sum(signs),n+1))/2**n


def payoff(price, win, fee):
    # Cost in dollars per share. Reserve another cent for adverse execution.
    return win-price-fee*price*(1-price)-0.01


def measure(rows, opened, reverse, tests, coverage, final):
    windows = defaultdict(list)
    for start,hit,p,q,fee in rows:
        if reverse:
            hit,p,q = 1-hit,q,p
        net = payoff(p,hit,fee)
        other = payoff(q,1-hit,fee)
        random = (net+other)/2
        favourite = net if p>q else other if p<q else random
        fav_hit = hit if p>q else 1-hit if p<q else 0.5
        windows[start].append((hit,fav_hit,net,random,favourite))
    days = defaultdict(list)
    for start,trades in windows.items():
        daily = days[(start-opened)//DAY]
        daily.append(tuple(map(mean,zip(*trades))))
    gains = []
    for group in days.values():
        hit,_,net,random,favourite = map(mean,zip(*group))
        gains.append((hit-0.5,net,net-random,net-favourite))
    n = len(rows)
    wins = sum(1-r[1] if reverse else r[1] for r in rows)
    if not n:
        return (0,0,0,0,None,None,None,None,None,None,coverage,"no settled trades")
    # Report trade-weighted figures. Also require consistency across daily blocks.
    avg = [round(100*mean(col),4) for col in zip(*(t for w in windows.values() for t in w))]
    pvalue = None
    verdict = "collecting"
    if final:
        if len(days)<20 or len(windows)<200 or coverage<95:
            verdict = "insufficient coverage"
        else:
            # All four claims must hold. Correct across every rule in this round.
            pvalue = min(1,max(map(sign_test,zip(*gains)))*tests)
            passed = avg[0]>50 and avg[2]>max(0,avg[3],avg[4]) and pvalue<0.05
            verdict = "passed paper test" if passed else "inconclusive"
    return (n,len(windows),len(days),wins,*avg,pvalue,coverage,verdict)


def report(db,now):
    records = []
    for opened, in db.execute("SELECT DISTINCT opened FROM trials ORDER BY opened").fetchall():
        if db.execute("SELECT 1 FROM results WHERE opened=? AND updated>=? LIMIT 1",
                      (opened,opened+ROUND+DAY)).fetchone():
            continue
        final = now>=opened+ROUND+DAY
        end = min(opened+ROUND,now-1200)
        rules = db.execute("SELECT account,minute FROM trials WHERE opened=?",(opened,)).fetchall()
        expected = max(1, (end-opened+299)//300 * len(SYMBOLS))
        checks = dict(db.execute("""SELECT minute,count(*) FROM checks WHERE start>=? AND start<?
                     AND status IN ('ok','flat','unusable quote','stale quote') GROUP BY minute""",
                     (opened,end)))
        for account,minute in rules:
            rows = db.execute("""SELECT start,hit,follow_price,opposite_price,fee,status
                       FROM paper_calls WHERE opened=? AND account=? AND minute=? AND start<?""",
                       (opened,account,minute,end)).fetchall()
            trades = [r[:5] for r in rows if r[5]=="ok" and r[1] is not None]
            coverage = round(100*checks.get(minute,0)/expected,2)
            for reverse in (False,True):
                summary = measure(trades,opened,reverse,2*len(rules),coverage,final)
                strategy = "opposite" if reverse else "follow"
                records.append((opened,account,minute,strategy,now,len(rows),*summary))
    with db:
        db.executemany("INSERT OR REPLACE INTO results VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",records)


if __name__=="__main__":
    report(connect(),int(time.time()))
