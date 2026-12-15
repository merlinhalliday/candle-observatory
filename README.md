# Candle Observatory

[Live dashboard](https://merlindigital.net/observatory/) · [Field notes](https://merlindigital.net/projects/runner)

A read-only study of BTC, ETH, SOL, XRP, DOGE, BNB and HYPE five-minute markets. Three small processes share a SQLite database. The website embeds the dashboard. Its release cycle is independent so a blog edit leaves the collectors running.

## Run locally

Use Python 3.12 and the same working directory for each process. No exchange credentials are needed.

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt pytest
python -m pytest -q
python collect.py
```

In two more terminals using that environment run `python scores.py` and `gunicorn -b 127.0.0.1:8130 app:server`. Open http://127.0.0.1:8130/observatory/. Optionally run `python scores.py 60` once to reconcile the previous 60 windows. A backfill supplies public account records only. The example button selects 15 December 2026 at 23:25 UTC and needs the original archive to show observations.

## Reading the data

* [Coinbase level2_batch](https://docs.cdp.coinbase.com/exchange/websocket-feed/channels) and [Polymarket market streams](https://docs.polymarket.com/market-data/realtime-data) provide snapshots and absolute size updates. Zero removes a price. Each second we sample up to five levels per side in price priority. Timestamps use the collector clock. Disconnects, crossed books and updates older than 15 seconds leave gaps. Quiet markets can also hit that cutoff.
* `store.history(db, "BTC", start, end)` reads a half-open UTC epoch interval across raw rows and Zstandard blocks. Each second maps to [Coinbase, Up, Down]. Each available book contains [bids, asks] with [price, size] pairs. Coinbase sizes are in base units, Polymarket in shares. The plotted midpoint needs both sides. The Up scale expresses cents per dollar.
* [Public activity](https://docs.polymarket.com/api-reference/feeds/list-trades) for each condition is filtered to the five minutes **before** opening. For each account compare the positive part of net Up and net Down volume. Ties abstain. IDs are SHA-256 digests of lowercase public addresses, shortened for display. Hashes are linkable pseudonyms.
* The live panel polls the next candle. It freezes the last available eligible tally before opening. Eligibility uses 25 or more resolved ballots and at least 55% correct for that asset. Two or more must agree unanimously. Refreshing a page after the fact cannot create a missing reading.
* Once the window ends we fetch the pre-open interval again to allow for reporting delays. Final counts can differ from the earlier poll. Only a closed Gamma market with explicit 1/0 prices scores, once per account and candle. Late reports, correlated accounts, small samples and selection bias limit interpretation. The leaderboard always reflects the latest cumulative record.

## VPS

Create a dedicated system user `observatory` with writable state in `/var/lib/observatory`. Copy the reviewed sources and assets to `/opt/observatory` as root with readable directories and install the dependencies in `/opt/observatory/env`. The service files in deploy/ set OBS_DB. Install in /etc/systemd/system, reload systemd and enable candle-books, candle-scores and candle-dashboard. Proxy /observatory/* unchanged to 127.0.0.1:8130.

Check /observatory/health for sample and poll freshness. Inspect journalctl for feed errors and check individual books for gaps. Monitor disk usage and copy consistent SQLite backups off-host using the SQLite backup API. History has no automatic expiry. The sampler stops below 8 GiB free. A single VPS is a single point of failure.
