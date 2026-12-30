import sqlite3
import pytest

from scholar.discovery import DAY, describe, snapshot


def test_equal_days_and_windows():
    result = describe([
        ("BTC", 0, 1, "Up", .7, .3),
        ("ETH", 0, -1, "Down", .3, .7),
        ("BTC", 300, -1, "Up", .7, .3),
        ("BTC", DAY, 1, "Up", .5, .5),
        ("BTC", DAY+300, 0, "Up", .4, .6),
        ("BTC", DAY+600, 1, "Up", None, .6),
        ("BTC", DAY+900, 1, "Up", 1, 0),
    ])
    assert result["windows"] == 3
    assert result["active_days"] == 2
    assert result["missing_marks"] == 1
    assert result["extreme_marks"] == 1
    assert result["accuracy_pct"] == 75
    assert result["against_favourite_pct"] == 25
    assert result["equal_marks_pct"] == 50
    assert result["gross_mark_gap_c"] == 25
    assert result["without_best_day_c"] == 0


def test_checkpoint_cutoff_and_missing_marks():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        CREATE TABLE shortlist(account,minute,updated,score);
        CREATE TABLE trials(account);
        CREATE TABLE markets(symbol,start,winner,recorded);
        CREATE TABLE net_positions(symbol,start,account,t0,t1,t2,t3,t4);
        CREATE INDEX net_accounts ON net_positions(account,symbol,start);
        CREATE TABLE prices(symbol,ts,up,down);
        INSERT INTO shortlist VALUES('a',1,1200,2),('b',4,1200,1);
        INSERT INTO trials VALUES('a');
        INSERT INTO markets VALUES('BTC',0,'Down',420),('BTC',300,'Up',1201),
                                  ('BTC',600,NULL,1000),('BTC',1000,'Up',1100);
        INSERT INTO net_positions SELECT symbol,start,'a',1,-1,0,0,0 FROM markets;
        INSERT INTO net_positions VALUES('BTC',0,'b',0,0,0,0,1);
        INSERT INTO prices VALUES('BTC',0,.4,.6),('BTC',60,.7,.3);
        PRAGMA query_only=ON;
    """)
    first, second = snapshot(db)["profiles"]
    assert first["in_trials"] and first["gross_mark_gap_c"] == 70
    assert first["without_best_day_c"] is None and first["missing_marks"] == 0
    assert not second["in_trials"] and second["missing_marks"] == 1
    assert second["windows"] == 0
    db.execute("PRAGMA query_only=OFF")
    db.execute("UPDATE shortlist SET updated=999 WHERE account='b'")
    with pytest.raises(ValueError):
        snapshot(db)
