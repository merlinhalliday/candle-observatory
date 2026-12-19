"""Daily private research sample. All times are UTC epoch seconds."""
import argparse
import json
import logging
import shutil
import time

import requests

from research import compare
from judge import report
from screen import screen, freeze
from collect import DATA, activity, identity, save_accounts
from store import DB, SYMBOLS, connect

DAY = 86400


def select_accounts(db, now):
    selected = set()
    for symbol in SYMBOLS:
        participation = dict(db.execute("""SELECT account,count(*) FROM net_positions
            WHERE symbol=? AND start>=? AND start<? GROUP BY account""",
            (symbol, now-7*DAY, now)))
        ordered = sorted(participation.values(), reverse=True)
        threshold = ordered[(len(ordered)-1)//2] if ordered else 1
        for metric in ("t0", "overall"):
            ranked = db.execute(f"""SELECT n.account, count(*) AS calls,
                avg(({metric}>0)=(winner='Up')) AS rate
                FROM net_positions n JOIN markets USING(symbol,start)
                WHERE symbol=? AND {metric}!=0 AND start<?
                GROUP BY n.account HAVING calls>=50 AND count(DISTINCT start/86400)>=3
                ORDER BY rate DESC,calls DESC,n.account""", (symbol,now)).fetchall()
            active = [r for r in ranked if participation.get(r[0],0)>=threshold]
            selected.update(r[0] for r in ranked[:10]+active[:10])
    return selected


def qualify(db, selected, now):
    with db:
        for account in selected:
            db.execute("""INSERT INTO accounts(account,first_qualified) VALUES (?,?)
                ON CONFLICT(account) DO UPDATE SET
                first_qualified=coalesce(first_qualified,excluded.first_qualified)""", (account,now))
            db.execute("INSERT OR REPLACE INTO accounts_of_interest VALUES (?,?)", (account,now))
        db.execute("DELETE FROM accounts_of_interest WHERE last_qualified<?", (now-7*DAY,))


class Client(requests.Session):
    last = 0

    def get(self, *args, **kwargs):
        time.sleep(max(0, self.last + 0.5 - time.monotonic()))
        if time.monotonic() >= self.deadline or shutil.disk_usage(DB.parent).free < 8*1024**3:
            raise TimeoutError("Time or disk reserve reached")
        self.last = time.monotonic()
        return super().get(*args, **kwargs)


def recover(db, client, accounts):
    # One recent condition often covers many of the missing wallets.
    tried = set()
    for account in accounts:
        if db.execute("SELECT 1 FROM accounts WHERE account=? AND wallet IS NOT NULL", (account,)).fetchone():
            continue
        markets = db.execute("""SELECT condition FROM net_positions JOIN imports USING(symbol,start)
            WHERE account=? ORDER BY start DESC LIMIT 10""", (account,)).fetchall()
        for condition, in markets:
            if condition in tried:
                continue
            tried.add(condition)
            try:
                people = {identity(row) for row in activity(client,condition)}
            except (requests.RequestException, ValueError, KeyError):
                logging.warning("Market lookup unavailable for %s", account)
                continue
            with db:
                save_accounts(db,people)
            if any(a==account for a,_,_ in people):
                break


def history(db, client, account, days, summary=False):
    """Stream private JSON lines to stdout. No wallet activity is written to SQLite."""
    row = db.execute("SELECT wallet FROM accounts WHERE account=?", (account,)).fetchone()
    if not row or not row[0]:
        raise ValueError("Use a mapped account ID from candidates or watchlist")
    params = dict(user=row[0],limit=500)
    totals = {}
    cutoff = int(time.time())-days*DAY if days else 0
    while True:
        response = client.get(DATA+"/activity",params=params,timeout=20)
        response.raise_for_status()
        page = response.json()
        for item in page["data"]:
            if item["proxy_wallet"].lower()!=params["user"]:
                raise ValueError("Wallet mismatch")
            if item["timestamp"]<cutoff:
                break
            if not summary:
                print(json.dumps(item))
                continue
            key = item["type"]+" "+(item.get("side") or "")
            group = totals.setdefault(key.strip(),[0,0.])
            group[0] += 1
            group[1] += float(item.get("usdc_size") or 0)
        if page["data"] and page["data"][-1]["timestamp"]<cutoff:
            break
        cursor = page["pagination"]["next_cursor"]
        if not cursor and not page["pagination"].get("has_more"):
            break
        if not cursor or cursor==params.get("cursor") or not page["data"]:
            raise ValueError("Incomplete activity")
        params["cursor"] = cursor
    if summary:
        print("Activity, events, gross USDC (all categories)")
        for key,(count,amount) in sorted(totals.items()):
            print(f"{key}, {count}, {amount:.2f}")


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history",metavar="ACCOUNT")
    parser.add_argument("--days",type=int,default=30,help="0 for entire available history")
    parser.add_argument("--summary",action="store_true",help="Summarise the requested wallet in memory")
    args = parser.parse_args()
    if args.summary and not args.history:
        parser.error("--summary requires --history")
    with Client() as client:
        client.deadline = time.monotonic()+6900
        if args.history:
            if args.days<0:
                parser.error("Days must be non-negative")
            history(connect(True),client,args.history,args.days,args.summary)
            return
        db = connect()
        now = int(time.time())
        selected = select_accounts(db,now)
        qualify(db,selected,now)
        compare(db,now)
        screen(db,now)
        freeze(db,[r[0] for r in db.execute("SELECT account FROM anchors")],int(time.time()))
        report(db,int(time.time()))
        accounts = [r[0] for r in db.execute("""SELECT account FROM accounts_of_interest
            UNION SELECT account FROM shortlist""")]
        recover(db,client,accounts)


if __name__=="__main__":
    run()
