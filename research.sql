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
       datetime(synced,'unixepoch') AS recent_sync_utc,
       CASE WHEN wallet IS NULL THEN 'missing wallet' WHEN error IS NOT NULL THEN error
            WHEN recent_cursor IS NOT NULL THEN 'catching up'
            WHEN complete THEN 'history fetched' ELSE 'partial' END AS coverage
FROM accounts a JOIN account_sync USING(account)
LEFT JOIN accounts_of_interest USING(account);

CREATE VIEW IF NOT EXISTS specialisation AS
SELECT n.account,n.symbol,count(*) AS markets,count(DISTINCT n.start/86400) AS days_active,
       a.t0,a.t0_total,a.overall,a.overall_total,
       round(100*avg(n.first_second<0),1) AS preopen_pct,
       round(100*avg(n.first_second>=240),1) AS last_minute_pct,
       round(100*avg(n.reversals>0),1) AS reversed_pct
FROM account_sync s CROSS JOIN net_positions n ON s.account=n.account
LEFT JOIN accuracy a USING(account,symbol) GROUP BY s.account,n.symbol;

CREATE VIEW IF NOT EXISTS exposure_accuracy AS
SELECT n.account,n.symbol,CASE WHEN abs(overall)<3000 THEN 'under 10'
       WHEN abs(overall)<30000 THEN '10 to under 100' ELSE '100+' END AS mean_net_shares,
       count(*) AS calls,round(100*avg((overall>0)=(winner='Up')),2) AS accuracy
FROM account_sync s CROSS JOIN net_positions n ON s.account=n.account
JOIN markets USING(symbol,start) WHERE overall!=0 GROUP BY s.account,n.symbol,3;

CREATE VIEW IF NOT EXISTS activity_summary AS
SELECT account,count(*) AS trades, count(DISTINCT ts/86400) AS days_active,
       date(min(ts),'unixepoch') AS earliest,date(max(ts),'unixepoch') AS latest,
       count(DISTINCT condition) AS markets,
       round(100*avg(slug GLOB '*-updown-5m-*'),2) AS five_minute_pct,
       round(100*avg(substr(slug,1,instr(slug,'-')-1)
          NOT IN ('btc','eth','sol','xrp','doge','bnb','hype')),2) AS other_slug_pct
FROM account_activity WHERE kind='TRADE' GROUP BY account;
