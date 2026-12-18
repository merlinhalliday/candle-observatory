# Candle Observatory

[Directional accuracy](https://merlindigital.net/observatory/) · [Original study](https://merlindigital.net/observatory/?study=1)

Every five minutes the collector checks completed five-minute markets for BTC, ETH, SOL, XRP, DOGE, BNB and HYPE. It waits ten minutes after close for reports. Flask reads the archive without polling. No exchange credentials are required.

## Net position accuracy

For each account and market I measure (Up bought − Up sold) − (Down bought − Down sold), in shares. Positive means Up, negative means Down. Zero and missing activity contribute no call. Selling Up alone therefore counts as Down exposure. A sale might simply unwind an earlier holding. These are changes implied by public fills. Transfers, incomplete histories and unobserved starting balances can make actual holdings different.

T0 is immediately before the window opens. T1 through T4 are immediately before 60, 120, 180 and 240 seconds. Include all reported trades strictly earlier than each cutoff, including pre-open trades. A trade stamped exactly at 60 seconds first counts at T2. Reversals replace the previous direction. Each nonzero account-market position gets one vote per checkpoint, regardless of size.

Each percentage is the fraction of those votes matching the published outcome. All pools counts across assets. The minimum sample applies only to the ranking column. Compare denominators before interpreting a change. Later samples can contain different markets and more information about the outcome.

- `net_positions` holds signed share differences by market and account with activity before the close. The overall field stores signed share-seconds. Each change contributes its size multiplied by seconds remaining, capped at 300 for pre-open activity. The sign gives one vote per market, including final-minute changes. Zero abstains.
- `accuracy` holds percentage columns `t0` through `t4` plus `overall` and their correct and total counts by account and asset. NULL means no calls. SQLite Web shows the percentages together in `checkpoint_accuracy`.
- For an existing archive, pause collection, back up the database and run `python positions.py` with the same OBS_DB to rebuild from imported fills. New imports score once in the same transaction.

## Accounts of interest

I want to know how much of a good record survives after I notice it. The most useful comparison is the same account on new markets, alongside everyone else in those markets.

Every day at 02:00 UTC I take four lists for each currency. I rank all observed history by T0 and Overall separately, then repeat each ranking among the top half by distinct markets participated in during the previous seven days. Any pre-close fill counts towards participation. Ties at the midpoint stay in. Until seven days have accumulated this uses the available history.

Each list takes up to ten accounts with at least 50 non-zero calls across three UTC market days for that currency and metric. Ties go to larger samples, then account ID. I combine duplicates and refresh the last qualification date. More than seven days without qualification ends active updates. The original selection date and data survive expiry and re-entry.

### Private SQLite Web views

- `watchlist` includes former participants. A blank last active selection means tracking has stopped. It shows public profile links, download status and the latest successful refresh boundary.
- `persistence` compares calls already recorded before first selection with cumulative 7, 14 and 30 day windows after selection. These start at first selection, ignoring the market already in progress. Filter to one asset or All, one metric and one period. A window can be open even when it contains results. Check calls and window_elapsed before interpreting it.
- `peers_pct` averages the success rates of other non-flat accounts in the same markets and metric, one equal weight per matched market. Check matched against calls. The 95% Wilson intervals are descriptive. Shared market movements can make calls correlated. Selection itself favours good historical scores.
- `specialisation` includes pre-open entries, late entries and reversals by asset. A reversal crosses from one non-zero direction to the other, even through a flat interval. Changes in the same second are combined.
- `exposure_accuracy` groups markets by the magnitude of time-averaged signed shares. Offsetting directions cancel. These bands describe sustained exposure.
- `activity_summary` measures active days, distinct markets and trade mix in the downloaded history. Five-minute and other-asset percentages use market slug patterns. A different naming convention can misclassify a market. Check coverage in watchlist before comparing accounts.

### Collection

Run `python watch.py` after rebuilding existing archives. On the VPS, install and enable `candle-research.timer` with its matching service. Keep `research.sql` alongside the Python files. The daily process runs at low priority, limits requests to two per second, reserves 8 GiB free and stops within two hours. Check `journalctl -u candle-research`, free space and watchlist coverage regularly.

The collector keeps the stable account hash and records the public proxy wallet privately. For older observations it looks up recent markets for selected accounts to recover missing mappings. A missing address remains flagged. No private keys are needed. Keep the database, backups and SQLite Web private.

The [wallet activity feed](https://docs.polymarket.com/trading/wallet-activity.md) covers public activity across categories, excluding deposits and withdrawals. Each account gets a recent refresh before older history is paged in round-robin order. The daily refresh overlaps the previous boundary by 24 hours. Cursor progress and records commit together. The event key includes an occurrence count so identical fills in one transaction can coexist. Historical coverage means reaching the end of the available feed. Earlier omissions and late corrections can remain. Activity alone cannot establish realised profit.


## Alternative definitions

These definitions use observed fills before close, including pre-open activity. The dashboard includes the first-buy baseline alongside Overall and the five checkpoints.

- Last buy takes the side of the latest purchase. Opposing purchases tied in that second leave the direction unknown.
- Largest buy takes the side of the largest individual purchase by shares. Opposing ties abstain. A single order can produce several fills.
- Closing net takes the sign of the same share difference immediately before 300 seconds.
- Single-sided participation filters out accounts buying both outcomes in the same market before scoring the first buy.

## First-buy baseline

Each public account gets at most one call per market. Its first recorded purchase for the condition before the end of the window sets the direction, however early it occurred. If both outcomes were bought during the same earliest second, the account has no unambiguous call. A seller with no qualifying purchase has no call either. These fills remain inspectable. Neither additional purchases nor sales change the first direction.

Accuracy equals correct calls divided by total calls. All combines the counts across assets, so a market with a single call has the same weight as every other call by that account. The pre-open filter restricts both the ranking and the account detail to calls with negative elapsed time. Select a minimum sample size and inspect the individual counts. A last-second favourite can have very high accuracy. This measure alone cannot establish skill, independence, profitability or an edge over market expectations.

## Data

- `markets` contains published closed 1/0 outcomes. `imports` holds the condition, official reference source, opening and final reference prices where supplied, import time and fill count.
- `fills` contains all returned [condition activity](https://docs.polymarket.com/api-reference/feeds/list-trades), including maker and taker rows, from the earliest available activity through import. Multiple rows can share a transaction. Inspect BLOB identifiers with hex(tx). The row id has no timing meaning. Matched rows alone cannot reconstruct a wallet's holdings. Reports after import and source omissions remain possible.
- `directions` contains one qualifying account-market observation with seconds from opening, direction, two-sided and sale flags, and correctness. `accuracy` stores cumulative counts per account and symbol. Re-importing a completed condition leaves totals unchanged.
- `candles` contains [Coinbase OHLCV](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles) for 60 and 300 seconds. `prices` holds [token price history](https://docs.polymarket.com/api-reference/markets/get-a-tokens-price-history) during each window. Missing prices stay NULL. These data do not indicate the bid/ask spread. See [queries.sql](queries.sql) for minute purchase prices and quantities before and during a market.
- `entries` preserves the original first in-window purchase experiment. Use [study.sql](study.sql) for the published ETH comparison. Its eligible population differs from the new leaderboard.

Times are Unix seconds in UTC. Addresses are shortened SHA-256 hashes. Treat them as linkable pseudonyms. No profile fields are stored.

## Run locally

Use Python 3.12 and a writable working directory.

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt pytest
python -m pytest -q
python collect.py 1
gunicorn -b 127.0.0.1:8130 app:server
```

Open http://127.0.0.1:8130/observatory/ and choose a minimum of one call for small samples. Pass a lookback in hours to collect.py (default 24). Failed activity pagination leaves a market available for retry. Use a longer lookback to revisit gaps. To reconstruct the ETH study call collect.update("ETH",1797344700,1797474300) after initialising the database. Minute history has limited upstream retention.

## Operations

Use OBS_DB to select the database. The service files under deploy/ assume /opt/observatory/study and a Python environment under /opt/observatory/env. Only proxy the dashboard on 8130. Check /observatory/health and journalctl -u candle-study. Monitor disk space. No automatic expiry is configured. The collector stops at an 8 GiB reserve.

The optional [read-only SQLite Web](https://github.com/coleifer/sqlite-web) service uses a separate virtual environment with sqlite-web 0.8.2. It binds only to loopback. Any local process with access to that port can read the database without a password. Use SSH local forwarding and keep this service out of the web proxy and public firewall rules.
