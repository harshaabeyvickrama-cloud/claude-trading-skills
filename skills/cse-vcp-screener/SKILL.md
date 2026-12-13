---
name: cse-vcp-screener
description: Screen Colombo Stock Exchange (CSE) stocks for Minervini Volatility Contraction Patterns (Stage 2 trend template, contracting bases, pivots, breakouts) using the upstream vcp-screener with CSE data and ASPI as the benchmark. Use when the user wants CSE swing candidates, VCP or tight-base setups, or breakout watchlists on the CSE.
---

# CSE VCP Screener

Runs the **unmodified** upstream `vcp-screener` analysis over every liquid CSE ordinary share,
with the local CSE cache standing in for FMP and the ASPI standing in for SPY.

## Prerequisites
- Python 3.10+, `pip install requests`
- A claude-trading-skills checkout (or `vcp-screener` in `~/.claude/skills/`)
- Network access to www.cse.lk

## Run
```bash
python3 skills/cse-vcp-screener/scripts/screen_cse_vcp.py \
  --upstream ../claude-trading-skills --output-dir reports/cse-vcp-$(date +%F)
# upstream flags pass through: --strict, --mode prebreakout, --top 20, --lookback-days 90 ...
```
CSE-specific flags: `--min-price` (LKR, default 10), `--min-turnover` (20-day median daily
turnover in LKR, default 2,000,000), `--no-refresh`, `--cache-dir`.

## Present
The Quick Scan and Setup Candidates tables, then the **CSE adaptation** footer. Always mention:
- RS is vs ASPI over ~240 sessions (the 12-month leg is half weight because CSE serves ~1 year).
- Prices are LKR; histories with >30% one-day jumps were back-adjusted (splits/bonus/rights),
  so check the company's announcements before trusting a pivot on those names.
- CSE liquidity is thin: a pivot breakout on low turnover means less than on the NYSE. Size with
  `position-sizer` and respect the board lot / price bands.

## Why not FMP?
FMP covers few or no CSE listings. This wrapper monkeypatches the screener's client, pre-filter
($10 / 200k shares -> LKR price and turnover floors), benchmark minimum (253 -> 200 sessions) and
removes Finviz links. Everything else is upstream code.
