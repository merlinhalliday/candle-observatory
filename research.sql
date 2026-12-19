CREATE TABLE IF NOT EXISTS peers (
    symbol TEXT, start INTEGER, t0_n INTEGER, t0_hits INTEGER, overall_n INTEGER, overall_hits INTEGER,
    PRIMARY KEY(symbol,start)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS samples (
    account TEXT, asset TEXT, metric TEXT, days INTEGER, updated INTEGER, window_elapsed INTEGER,
    calls INTEGER, hits INTEGER, low95 REAL, high95 REAL, matched INTEGER, peers_pct REAL,
    PRIMARY KEY(account,asset,metric,days)
) WITHOUT ROWID;

CREATE VIEW IF NOT EXISTS persistence AS
SELECT account,asset,metric,CASE days WHEN 0 THEN 'Before' ELSE '+'||days||' days' END AS period,
       calls,round(100.0*hits/nullif(calls,0),2) AS accuracy,low95,high95,matched,peers_pct,
       window_elapsed,datetime(updated,'unixepoch') AS updated_utc
FROM samples;

CREATE VIEW IF NOT EXISTS watchlist AS
SELECT a.account,a.username,a.profile_url,
       datetime(first_qualified,'unixepoch') AS first_utc,
       datetime(last_qualified,'unixepoch') AS last_active_selection_utc,
       wallet IS NOT NULL AS mapped
FROM accounts a LEFT JOIN accounts_of_interest USING(account)
WHERE first_qualified IS NOT NULL;

CREATE VIEW IF NOT EXISTS specialisation AS
SELECT n.account,n.symbol,count(*) AS markets,count(DISTINCT n.start/86400) AS days_active,
       a.t0,a.t0_total,a.overall,a.overall_total,
       round(100*avg(n.first_second<0),1) AS preopen_pct,
       round(100*avg(n.first_second>=240),1) AS last_minute_pct,
       round(100*avg(n.reversals>0),1) AS reversed_pct
FROM watchlist s CROSS JOIN net_positions n ON s.account=n.account
LEFT JOIN accuracy a USING(account,symbol) GROUP BY s.account,n.symbol;

CREATE VIEW IF NOT EXISTS exposure_accuracy AS
SELECT n.account,n.symbol,CASE WHEN abs(overall)<3000 THEN 'under 10'
       WHEN abs(overall)<30000 THEN '10 to under 100' ELSE '100+' END AS mean_net_shares,
       count(*) AS calls,round(100*avg((overall>0)=(winner='Up')),2) AS accuracy
FROM watchlist s CROSS JOIN net_positions n ON s.account=n.account
JOIN markets USING(symbol,start) WHERE overall!=0 GROUP BY s.account,n.symbol,3;

CREATE TABLE IF NOT EXISTS shortlist (
    account TEXT, minute INTEGER, windows INTEGER, calls INTEGER, active_days INTEGER,
    accuracy REAL, edge_cents REAL, score REAL, updated INTEGER,
    PRIMARY KEY(account,minute)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS trials (
    opened INTEGER, account TEXT, minute INTEGER,
    PRIMARY KEY(opened,account,minute)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS checks (
    start INTEGER, minute INTEGER, symbol TEXT, seen REAL, quoted REAL, status TEXT,
    up REAL, down REAL, fee REAL, up_time REAL, down_time REAL,
    PRIMARY KEY(start,minute,symbol)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS signals (
    start INTEGER, minute INTEGER, symbol TEXT, account TEXT, net REAL,
    PRIMARY KEY(start,minute,symbol,account)
) WITHOUT ROWID;

CREATE VIEW IF NOT EXISTS paper_calls AS
SELECT t.opened,s.account,s.minute,s.start,s.symbol,s.net,c.status,c.seen,c.quoted,
       c.up,c.down,c.fee,m.winner,
       CASE WHEN s.net>0 THEN c.up ELSE c.down END AS follow_price,
       CASE WHEN s.net>0 THEN c.down ELSE c.up END AS opposite_price,
       (s.net>0)=(m.winner='Up') AS hit
FROM signals s JOIN checks c USING(start,minute,symbol)
JOIN trials t ON t.account=s.account AND t.minute=s.minute
 AND s.start>=t.opened AND s.start<t.opened+2592000
LEFT JOIN markets m USING(symbol,start);

CREATE TABLE IF NOT EXISTS results (
    opened INTEGER, account TEXT, minute INTEGER, strategy TEXT, updated INTEGER,
    detected INTEGER, trades INTEGER, windows INTEGER, days INTEGER, wins INTEGER,
    accuracy REAL, favourite_accuracy REAL, net_cents REAL, random_cents REAL,
    favourite_cents REAL, adjusted_p REAL, coverage REAL, verdict TEXT,
    PRIMARY KEY(opened,account,minute,strategy)
) WITHOUT ROWID;

CREATE VIEW IF NOT EXISTS paper_results AS
SELECT datetime(opened,'unixepoch') AS started_utc,a.username,r.account,
       'T'||minute AS checkpoint,strategy,verdict,detected,trades,windows,days,wins,
       accuracy,favourite_accuracy,net_cents,random_cents,favourite_cents,
       adjusted_p,coverage,datetime(updated,'unixepoch') AS updated_utc
FROM results r LEFT JOIN accounts a USING(account);

CREATE VIEW IF NOT EXISTS candidates AS
SELECT s.account,a.username,a.profile_url,'T'||minute AS checkpoint,windows,calls,
       active_days,accuracy,edge_cents,score,datetime(updated,'unixepoch') AS updated_utc
FROM shortlist s LEFT JOIN accounts a USING(account) ORDER BY score DESC;
CREATE TABLE IF NOT EXISTS anchors (account TEXT PRIMARY KEY);

CREATE INDEX IF NOT EXISTS signal_rules ON signals(account,minute,start);
CREATE VIEW IF NOT EXISTS paper_monitor AS
SELECT datetime(start,'unixepoch') AS open_utc,'T'||minute AS checkpoint,
       count(*) AS feeds,sum(status='flat') AS flat,sum(status='ok') AS quoted,
       sum(status='unusable quote') AS unavailable,sum(status='stale quote') AS stale,
       sum(status IN ('late feed','feed error')) AS missed,
       round(max(seen-start-minute*60),2) AS max_delay_s
FROM checks GROUP BY start,minute ORDER BY start DESC,minute DESC;

CREATE VIEW IF NOT EXISTS paper_progress AS
SELECT datetime(opened,'unixepoch') AS started_utc,username,account,
       'T'||minute AS checkpoint,count(*) AS settled,count(DISTINCT start) AS windows,
       round(100*avg(hit),2) AS follow_accuracy,
       round(100*avg(hit-follow_price-fee*follow_price*(1-follow_price)-0.01),2) AS follow_cents,
       round(100*avg(1-hit-opposite_price-fee*opposite_price*(1-opposite_price)-0.01),2) AS opposite_cents
FROM paper_calls LEFT JOIN accounts USING(account)
WHERE status='ok' AND winner IN ('Up','Down') GROUP BY opened,account,minute;

-- A one-minute delay proxy for the locked cohort. Never used in paper results.
CREATE VIEW IF NOT EXISTS historical_replay AS
WITH raw AS (
    SELECT t.opened,t.account,t.minute,n.start,n.symbol,m.winner,
           CASE t.minute WHEN 0 THEN n.t0 WHEN 1 THEN n.t1 WHEN 2 THEN n.t2 ELSE n.t3 END AS net,
           p.up,p.down,CASE WHEN n.symbol='BTC' THEN 0.05 ELSE 0.01 END AS fee
    FROM trials t CROSS JOIN net_positions n ON n.account=t.account
    JOIN markets m ON m.symbol=n.symbol AND m.start=n.start
    JOIN prices p ON p.symbol=n.symbol AND p.ts=n.start+(t.minute+1)*60
    WHERE t.minute<4 AND n.start>=t.opened-1209600 AND n.start+300<=t.opened
      AND p.up BETWEEN 0.1 AND 0.9 AND p.down BETWEEN 0.1 AND 0.9
), bets AS (
    SELECT account,opened,start,minute,(net>0)=(winner='Up') AS hit,fee,
           CASE WHEN net>0 THEN up ELSE down END AS p,
           CASE WHEN net>0 THEN down ELSE up END AS q
    FROM raw WHERE net!=0
), returns AS (
    SELECT *,hit-p-fee*p*(1-p)-0.01 AS follow,
           1-hit-q-fee*q*(1-q)-0.01 AS opposite FROM bets
)
SELECT datetime(opened,'unixepoch') AS trial_utc,username,account,'T'||minute AS checkpoint,
       count(*) AS calls,count(DISTINCT start) AS windows,round(100*avg(hit),2) AS accuracy,
       round(100*avg(follow),2) AS follow_cents,round(100*avg(opposite),2) AS opposite_cents,
       round(50*avg(follow+opposite),2) AS random_cents,
       round(100*avg(CASE WHEN p>q THEN follow WHEN p<q THEN opposite
                     ELSE (follow+opposite)/2 END),2) AS favourite_cents
FROM returns LEFT JOIN accounts USING(account) GROUP BY opened,account,minute;
