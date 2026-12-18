"""Daily private research sample. All times are UTC epoch seconds."""
from collections import Counter
from hashlib import sha256
import json
import logging
import shutil
import sqlite3
import sys
import time

import requests

from research import compare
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
            db.execute("INSERT OR IGNORE INTO account_sync(account) VALUES (?)", (account,))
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
        if db.execute("SELECT wallet FROM accounts WHERE account=?", (account,)).fetchone()[0]:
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


def events(account, wallet, rows, tail):
    # Keep identical fills within a transaction, including across page boundaries.
    second, previous = json.loads(tail) if tail else (None, {})
    seen = Counter(previous)
    records = []
    for row in rows:
        ts = int(row["timestamp"])
        if row["proxy_wallet"].lower()!=wallet or (second is not None and ts>second):
            raise ValueError("Unexpected wallet or activity order")
        if ts != second:
            seen.clear()
            second = ts
        fields = tuple(row.get(k) for k in ("type","condition_id","token_id","outcome",
                       "side","size","usdc_size","price","transaction_hash","slug"))
        key = sha256(json.dumps(fields[:9]).encode()).digest()[:16]
        seen[key.hex()] += 1
        records.append((account, ts, key, seen[key.hex()], *fields))
    return records, json.dumps([second,seen])


def sync_page(db, client, account, history=False):
    state = db.execute("""SELECT * FROM account_sync JOIN accounts USING(account)
                          WHERE account=?""", (account,)).fetchone()
    mode = "history" if history else "recent"
    cursor = state[mode+"_cursor"]
    params = dict(user=state["wallet"],limit=500)
    # The activity API excludes deposits and withdrawals by default.
    if cursor:
        params["cursor"] = cursor
    started = state["recent_start"] or int(time.time())
    response = client.get(DATA+"/activity",params=params,timeout=20)
    if cursor and response.status_code==400:
        with db:
            db.execute(f"""UPDATE account_sync SET {mode}_cursor=NULL,{mode}_tail=NULL
                           WHERE account=?""",(account,))
    response.raise_for_status()
    page = response.json()
    following = page["pagination"]["next_cursor"]
    if (following and (following==cursor or not page["data"])) or (
            not following and page["pagination"].get("has_more")):
        raise ValueError("Incomplete pagination")
    records, tail = events(account,state["wallet"],page["data"],state[mode+"_tail"])
    with db:
        db.executemany("INSERT OR IGNORE INTO account_activity VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       records)
        if history or state["synced"] is None:
            # Seed history with the first page. Maintain an independent daily cursor.
            db.execute("""UPDATE account_sync SET history_cursor=?,history_tail=?,complete=?,
                       synced=coalesce(synced,?),error=NULL WHERE account=?""",
                       (following,tail if following else None,int(not following),started,account))
            return bool(history and following)
        if following and records[-1][1] >= state["synced"]-DAY:
            db.execute("""UPDATE account_sync SET recent_cursor=?,recent_tail=?,recent_start=?
                          WHERE account=?""", (following,tail,started,account))
            return True
        db.execute("""UPDATE account_sync SET recent_cursor=NULL,recent_tail=NULL,
                   recent_start=NULL,synced=?,error=NULL WHERE account=?""",(started,account))
        return False


def download(db, client, accounts, history, rounds=None):
    pending = list(accounts)
    while pending and rounds != 0:
        more = []
        for account in pending:
            try:
                if sync_page(db,client,account,history):
                    more.append(account)
            except (requests.RequestException,ValueError,KeyError) as exc:
                status = getattr(getattr(exc,"response",None),"status_code",None)
                error = str(status or type(exc).__name__)
                with db:
                    db.execute("UPDATE account_sync SET error=? WHERE account=?", (error,account))
                logging.warning("Activity unavailable for %s (%s)",account,error)
                if status==429:
                    time.sleep(30)
        pending = more
        if rounds is not None:
            rounds -= 1


def run(pilot=False):
    db = connect()
    deadline = time.monotonic()+6900
    now = int(time.time())
    if shutil.disk_usage(DB.parent).free < 8*1024**3:
        raise RuntimeError("Disk reserve reached")
    selected = select_accounts(db,now)
    qualify(db,selected,now)
    compare(db,now)
    db.row_factory = sqlite3.Row
    accounts = [r[0] for r in db.execute("""SELECT account FROM accounts_of_interest
        JOIN account_sync USING(account) ORDER BY synced,account""")]
    print(len(selected),"qualified,",len(accounts),"active",flush=True)
    if pilot:
        accounts = accounts[:3]
    with Client() as client:
        client.deadline = deadline
        recover(db,client,accounts)
        mapped = [a for a in accounts if db.execute(
            "SELECT wallet FROM accounts WHERE account=?", (a,)).fetchone()[0]]
        print(len(mapped),"mapped",flush=True)
        download(db,client,mapped,False,1 if pilot else None)
        incomplete = [a for a in mapped if db.execute(
            "SELECT 1 FROM account_sync WHERE account=? AND complete=0 AND synced IS NOT NULL AND error IS NULL",
            (a,)).fetchone()]
        download(db,client,incomplete,True,2 if pilot else None)
        print(db.execute("SELECT count(*) FROM account_sync WHERE complete=1").fetchone()[0], "histories fetched")


if __name__=="__main__":
    run("--pilot" in sys.argv)
