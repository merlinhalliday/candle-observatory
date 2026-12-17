# Candle Observatory

[Explorer](https://merlindigital.net/observatory/) · [ETH case study](https://merlindigital.net/projects/runner)

A historical study of first purchases in five-minute BTC, ETH, SOL, XRP, DOGE, BNB and HYPE markets. The dashboard stays on the chosen results without polling. Use Latest to fetch the latest available window.

## Run locally

Python 3.12, no exchange credentials. From the project directory:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt pytest
python -m pytest -q
python collect.py 1
gunicorn -b 127.0.0.1:8130 app:server
```

Open http://127.0.0.1:8130/observatory/ and lower the minimum to five markets for an hour of data. The numeric argument is the number of hours to check. The default is 24. New installations need their own data. For the original study, run this once from Python with the same OBS_DB as the server:

```python
from collect import update
update("ETH", 1797344700, 1797431100)
```

## Data flow

1. Fetch completed [Coinbase OHLCV candles](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles) at 60 and 300 seconds. Each five-minute market is identified by symbol and UTC opening time.
2. Wait ten minutes after close. Accept only closed Gamma markets with explicit 1/0 prices. Read both Polymarket token histories at 60 seconds. Leave gaps as NULL. Resolution ticks are excluded from the price series.
3. Page through [public activity](https://docs.polymarket.com/api-reference/feeds/list-trades) with both maker and taker records. Filter to purchases timestamped from the open up to, but excluding, the close. Combine purchases in the same first second by share quantity. Omit accounts buying both outcomes during that first second because the order is ambiguous.
4. Store one observation per account and market, including seconds since opening, first price, side and whether it bought both sides during the window. Only a truncated hash of the public address is stored. This pseudonym is linkable. Raw activity and profile information are discarded.
5. Save observations and outcome together. A failed page leaves the market eligible for retry. Each scheduled run checks the last 24 hours for missing windows. Already committed records are immutable. Late corrections and reports after import are not incorporated. After extended downtime the import resumes at the last saved market. A failed connection gets one retry.

## Interpreting the table

One hypothetical share held to settlement scores 1 minus entry price if correct, otherwise minus entry price. Fees, sizing, pre-existing positions and subsequent activity are outside the calculation. Scores cannot establish account earnings or intent. The two-sided filter uses information from the entire market.

Coverage divides qualifying observations by the number of available settled markets. Daily activity uses elapsed days including inactivity, starting at the first available market. A partial day alone is too short for this metric. Win rate and mean price weight each market equally.

First half applies the minimum and ranks using the earlier half of the selected window only. The original ten accounts remain in the comparison even if they disappear. The ETH study selects the day beginning 2026-12-15 14:25 UTC. Only a full archive can reproduce it. Many accounts share the same market outcome, so the observations are correlated.

The explorer reports how many settled markets had at least one unambiguous first buy before applying filters. Empty activity windows remain in the coverage denominator. To reproduce the follow-up, load another 12 hours through epoch 1797474300 and run `study.sql` against the database.

## Operations

Flask reads SQLite in read-only mode. The dashboard uses Plotly.js from the installed Python package. Only the scheduled collector writes. The original per-second archive has a different schema and should be kept separately.

On the VPS, source lives at /opt/observatory/study, the Python environment at /opt/observatory/env and state at /var/lib/observatory/study.sqlite. Use the observatory system account and install the units under deploy/ into /etc/systemd/system. After daemon-reload, start candle-study.service for the initial import and enable candle-study.timer and candle-dashboard.service with --now. Retire candle-books and candle-scores before switching. Proxy /observatory/* unchanged to localhost port 8130.

The timer runs every five minutes. /observatory/health checks that every asset has a resolved market in the last hour. Use journalctl -u candle-study to check failures. Monitor disk space and use SQLite's backup API for consistent snapshots. There is no expiry, and the collector stops at an 8 GiB free-space reserve.
