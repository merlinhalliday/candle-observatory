"""Copy the study without the two retired wallet-history tables. Run with writers paused."""
from pathlib import Path
import sqlite3
import sys
import store


def compact(source, destination):
    if destination.exists() or not source.is_file():
        raise ValueError("Use an existing source and a new destination")
    store.DB = destination.resolve()
    db = store.connect()
    db.execute("ATTACH DATABASE ? AS old", (source.resolve().as_uri()+"?mode=ro",))
    tables = db.execute("SELECT name FROM old.sqlite_master WHERE type='table'").fetchall()
    for name, in tables:
        if name in ("account_activity","account_sync","sqlite_sequence"):
            continue
        if not name.isidentifier():
            raise ValueError(name)
        cols = ",".join(r[1] for r in db.execute(f"PRAGMA old.table_info({name})"))
        with db:
            db.execute(f"INSERT INTO main.{name}({cols}) SELECT {cols} FROM old.{name}")
        print(name,db.execute("SELECT changes()").fetchone()[0],flush=True)
    if db.execute("PRAGMA main.quick_check").fetchone()!=("ok",):
        raise ValueError("Database check failed")
    db.close()


if __name__=="__main__":
    compact(Path(sys.argv[1]),Path(sys.argv[2]))
