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

- `watchlist` includes former participants. A blank last active selection means tracking has stopped. It shows mapped public profile links and qualification dates.
- `persistence` compares calls already recorded before first selection with cumulative 7, 14 and 30 day windows after selection. These start at first selection, ignoring the market already in progress. Filter to one asset or All, one metric and one period. A window can be open even when it contains results. Check calls and window_elapsed before interpreting it.
- `peers_pct` averages the success rates of other non-flat accounts in the same markets and metric, one equal weight per matched market. Check matched against calls. The 95% Wilson intervals are descriptive. Shared market movements can make calls correlated. Selection itself favours good historical scores.
- `specialisation` includes pre-open entries, late entries and reversals by asset. A reversal crosses from one non-zero direction to the other, even through a flat interval. Changes in the same second are combined.
- `exposure_accuracy` groups markets by the magnitude of time-averaged signed shares. Offsetting directions cancel. These bands describe sustained exposure.

### Forward study

My question is whether I could have seen a position in time to act on it. A good record calculated after settlement can disappear by the time another participant sees a quote.

1. **Screen.** At 02:00 UTC, `candidates` ranks the top 100 account/checkpoint combinations from up to 14 days of local data. Require 100 different five-minute windows across three UTC dates. Keep observed prices between 10¢ and 90¢. Average the outcome minus the checkpoint mark across simultaneous assets, then across windows. The score deducts two estimated standard errors to reduce the influence of small noisy samples. This is a discovery heuristic subject to selection bias.
2. **Freeze.** Before a round opens, keep the four original research accounts in the private `anchors` table and fill up to ten places with the strongest positive scores, one place per account. Test every checkpoint T0–T4 on all seven currencies. Lock the list for 30 days even when daily rankings change. Overall uses future information and cannot provide a live signal.
3. **Observe.** Each minute the VPS reads public condition fills from the start of trading. It computes signed shares available at polling time with timestamps strictly before the checkpoint, including pre-open activity. Zero abstains. The time recorded is when the snapshot finished. A reversal can change the next checkpoint. Missed observations are never reconstructed for this test.
4. **Price.** Wait five seconds after observation. Read both books and price ten shares through visible asks in ascending order. Require both sides to have depth and average prices from 10¢ to 90¢. Reject observations later than 15 seconds, quotes completed after 30 seconds, book timestamps before observation or more than two seconds ahead, and books over five seconds apart. Keep only the summary. Use the market fee schedule and a further 1¢ per share for execution uncertainty. These paper prices cannot guarantee fills.
5. **Compare.** Hold one direction through settlement per account, market and checkpoint. Each strategy is evaluated separately. The opposite strategy takes the other outcome. A random coin has a 50% expected win rate and the average of both sides' net results. The favourite uses the more expensive side, splitting ties. Results are cents per share, with no compounding or portfolio sizing.

### Reading private results

- `historical_replay` uses archived minute prices one minute after T0–T3 for the locked cohort over up to 14 days before selection. T4 has no later in-window mark. It uses a [fee approximation](https://docs.polymarket.com/trading/fees) of 0.05 for BTC and 0.01 for other assets multiplied by price times one minus price, plus 1¢. This uses the same history that helped choose the accounts. It cannot establish when a trade became visible or what price someone could have obtained.
- `paper_monitor` shows feed delays and skipped quotes. `paper_calls` retains each signal including rejected attempts. `paper_progress` updates on settlement. `paper_results` refreshes daily with a 20-minute settlement allowance. Coverage measures timely feed reads across expected markets. Compare detected with trades to see additional exclusions.
- After 30 days plus one day for late settlements, require 95% feed coverage, 200 distinct windows and 20 active trial days. Average simultaneous asset results within each window and average windows by trial day. Use exact one-sided sign tests on non-tied days for win rate above 50%, net return above zero and net return above each baseline. Use the largest p-value because all four conditions must pass. Multiply it by the number of accounts × checkpoints × directions in this round, capped at one. Require adjusted p below 0.05 and positive trade-weighted margins on all four comparisons.
- This tests consistency under an independent-day sign assumption. Common trends across days, missing liquidity, multiple rounds and changing market conditions limit inference. A pass is evidence worth replicating in a fresh period. A failed threshold is inconclusive.

### Wallet research on demand

`watch.py --history ACCOUNT --days 30 --summary` fetches public [wallet activity](https://docs.polymarket.com/trading/wallet-activity.md) in memory. Use a full internal ID from SQLite Web. Omit --summary to stream JSON lines, or use --days 0 for all available pages. Gross activity is not reconciled profit. No scheduled wallet activity downloads or stored wallet transaction histories remain. The normal per-market fills and aggregate study continue to grow.

Run with the study virtual environment and OBS_DB set. Keep wallet output and SQLite Web private. Install candle-live.timer and its service alongside candle-study and candle-research. For an older wallet archive, pause writers, run `python compact.py old.sqlite new.sqlite`, check the new database and swap it in with a rollback copy. Resume collection and restart the read-only services.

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
