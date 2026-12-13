---
name: cse-market-breadth
description: Score Colombo Stock Exchange (CSE) market breadth 0-100 (share of CSE stocks above their moving average, trend, cycle, divergence vs ASPI) using the upstream market-breadth-analyzer unchanged. Use when the user asks how healthy the CSE/ASPI rally is, about CSE participation, or for the CSE daily market-regime check.
---

# CSE Market Breadth

Builds a CSE breadth series in TraderMonty's `market_breadth_data.csv` schema and runs the
**unmodified** `market-breadth-analyzer` skill on it, so scoring, zones and exposure bands are
identical to the US version.

## Prerequisites
- Python 3.10+, `pip install requests pandas scipy`
- A checkout of https://github.com/tradermonty/claude-trading-skills (or the
  `market-breadth-analyzer` skill installed in `~/.claude/skills/`)
- Network access to www.cse.lk

## Run
```bash
python3 skills/cse-market-breadth/scripts/run_cse_breadth.py \
  --upstream ../claude-trading-skills --output-dir reports/cse-breadth-$(date +%F)
```
Flags: `--no-refresh` (use cache), `--ma 50|200|auto`, `--min-turnover <LKR>` (drop illiquid
names from breadth), `--run-id` (for exposure-coach provenance).

## Present
Composite score, zone and exposure band from the report, then the **CSE adaptation** footer:
- Breadth uses the **50-day SMA** until the cache has >= 400 sessions, then the 200-day SMA
  (`--ma auto`). Columns are still labelled "200MA" because the analyzer reads those names.
- "S&P 500" in the report means **ASPI**.
- Percentile and cycle components rest on <1 year of breadth history at first; say so.
- The analyzer prints a "degraded freshness check" warning because the data is served locally; the
  CSV date check still runs.

## Method
Breadth_Index_Raw = share of MA-eligible stocks closing above their N-day SMA (untraded days carry
the last close for up to 5 sessions). EMA8 and EMA{50|200} of that, hysteresis trend (0.001), peaks
and troughs via `scipy.signal.find_peaks` with Monty's parameters for that MA. Bearish_Signal =
trend down and EMA8 < long EMA.
