---
name: cse-data
description: Refresh and read the local Colombo Stock Exchange (CSE) price cache (all listed ordinary shares, daily bars, ASPI) from cse.lk's public endpoints. Use before any CSE skill, or when the user asks for CSE prices, quotes, indices or sector moves. No API key.
---

# CSE Data Adapter

Shared data layer for the CSE ports of claude-trading-skills. Pulls from the JSON
endpoints behind www.cse.lk (no key) and caches one CSV per symbol under
`~/.cache/cse-trading/` (override with `CSE_CACHE_DIR` or `--cache-dir`).

## Refresh

```bash
python3 skills/cse-data/scripts/cse_client.py            # all N/X-class shares (~277), ~6 min first run
python3 skills/cse-data/scripts/cse_client.py --symbols JKH.N0000 COMB.N0000
```
Symbols fetched in the last 6 hours are skipped (`--max-age-hours`). Requests are
sequential with a 0.25 s pause (`CSE_REQUEST_DELAY`); keep it polite.

## What you get
- `universe.json` – today's quote for every security (OHLC, volume, turnover, market cap)
- `bars/<SYMBOL>.csv` – daily `date,open,high,low,close,volume`
- `bars/ASPI.csv` – ASPI daily closes
- Python: `fetch_index_snapshot()` (ASPI, S&P SL20), `fetch_sectors()` (S&P/CSE industry indices)

## Limits to tell the user about
- **~1 year of history** per request. The cache merges, so history grows if refreshed at least every few months.
- **No daily open** in history (open = previous close; real open for the latest session).
- **Unadjusted prices.** `adjust_for_corporate_actions()` back-adjusts >30% one-day jumps (CSE price
  bands make those almost always splits/bonus/rights). Heuristic; check announcements.
- Undocumented endpoints: no SLA, may change. On failure the client raises `CSEError`; never treat a
  failed refresh as a quiet market.
