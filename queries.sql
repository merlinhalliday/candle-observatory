-- Run one statement at a time in SQLite Web. All timestamps are UTC.
-- Overall directional accuracy. Increase the sample minimum as the archive grows.
SELECT account, sum(correct) AS hits, sum(total) AS calls,
       round(100.0 * sum(correct) / sum(total), 2) AS accuracy_pct
FROM accuracy GROUP BY account HAVING sum(total) >= 100
ORDER BY accuracy_pct DESC, calls DESC LIMIT 100;

-- Paste the selected account hash here to see the underlying market calls.
SELECT symbol, datetime(start,'unixepoch') AS window_utc, elapsed, side, winner,
       correct, bought_both, sold, reference, final
FROM directions JOIN markets USING(symbol,start) JOIN imports USING(symbol,start)
WHERE account = 'a78e5329a1b4ea5d' ORDER BY start DESC LIMIT 200;

-- All matched rows for a single market, including buys before T-0 and exits.
-- Negative seconds indicate earlier activity. Rows at +300 or later do not vote.
SELECT id, datetime(ts,'unixepoch') AS utc, ts-start AS seconds, account,
       action, side, price, size, hex(tx) AS transaction_hash
FROM fills WHERE symbol='BTC' AND start=1797517500 ORDER BY ts,id;

-- Per-minute price range and quantity of reported purchases, including pre-open.
-- This is buyer-side matched activity, not a quoted bid/ask or total venue volume.
SELECT datetime(ts/60*60,'unixepoch') AS minute, side, count(*) AS purchases,
       min(price), max(price), sum(size) AS shares,
       sum(price*size)/sum(size) AS weighted_price
FROM fills WHERE symbol='BTC' AND start=1797517500 AND action='BUY'
GROUP BY ts/60,side ORDER BY ts/60,side;

-- All reported participants, including accounts excluded from directional scoring.
WITH participants AS (
 SELECT account, min(ts-start) AS first_second, count(*) AS records,
        sum(action='BUY') AS buys, sum(action='SELL') AS sales
 FROM fills WHERE symbol='BTC' AND start=1797517500 GROUP BY account
)
SELECT p.*, d.side, d.correct FROM participants p LEFT JOIN directions d
ON d.account=p.account AND d.symbol='BTC' AND d.start=1797517500;
