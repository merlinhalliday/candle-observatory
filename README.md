# Candle Observatory

[Directional accuracy](https://merlindigital.net/observatory/) · [Original study](https://merlindigital.net/observatory/?study=1)

Every five minutes the collector checks completed five-minute markets for BTC, ETH, SOL, XRP, DOGE, BNB and HYPE. It waits ten minutes after close for reports. Flask reads the archive without polling. No exchange credentials are required.

## What counts as a call?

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
