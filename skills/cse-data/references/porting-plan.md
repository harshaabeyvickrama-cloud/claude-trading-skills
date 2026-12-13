# CSE port of claude-trading-skills

Runs [tradermonty/claude-trading-skills](https://github.com/tradermonty/claude-trading-skills)
against the **Colombo Stock Exchange (CSE)**. Upstream skills are reused unmodified where
possible; this repo adds a CSE data adapter and thin wrappers that swap in CSE data.

## Verdict: feasible for the price-based half of the repo

- **Prices:** yes. cse.lk's public JSON endpoints (the ones its website calls) give a daily quote
  for all ~280 listed securities and ~1 year of daily high/low/close/volume per stock, plus ASPI,
  S&P SL20 and the S&P/CSE industry indices. No key, no cost. They are undocumented, so they can
  change without notice.
- **Limits:** about 1 year of history per request (the cache merges, so history grows over time);
  no daily open in history; prices unadjusted for splits/bonus/rights (handled with a heuristic).
- **Fundamentals:** no. There is no free CSE fundamentals feed; financials are PDFs in CSE
  announcements. Earnings/dividend/valuation screeners need a new data source before they port.
- **Not applicable on CSE:** options, futures, short selling, 13F flows, US macro/earnings calendars,
  US tax, Alpaca.

## What works today

| Skill | Status | How |
|---|---|---|
| `cse-data` | built | `skills/cse-data/scripts/cse_client.py` – refresh and cache all N/X-class shares + ASPI |
| `cse-market-breadth` | built, tested on live data | builds Monty-schema breadth CSV from CSE stocks, runs upstream `market-breadth-analyzer` unchanged |
| `cse-vcp-screener` | built, tested on live data | runs upstream `vcp-screener` with a CSE client, ASPI benchmark and LKR liquidity filter |
| position-sizer, trader-memory-core, drawdown-circuit-breaker, pre-trade-discipline-gate, exit-manager, trade-performance-coach, weekly-performance-digest, signal-postmortem (manual prices), backtest-expert, edge-* research skills | **use upstream as is** | market-agnostic; no US data needed |

First live run (data to 2026-12-11): breadth 58.5/100 Neutral (150 of 276 stocks above their
50-day SMA, exposure band 60-75%); VCP screen 277 -> 43 liquid -> 12 trend-template passes ->
11 scored, no strict VCPs, 4 "Developing VCP" names within 3.5% of pivot.

## Skill-by-skill porting map

**A. Port next with the same adapter (price/volume only)**
- `uptrend-analyzer` – rebuild Monty's uptrend ratio from CSE bars; needs a stock-to-sector map
  (CSE's company endpoint has no sector field; source the S&P/CSE industry group constituents).
- `relative-strength-ranker`, `stockbee-momentum-burst-screener`, `stockbee-20pct-study`,
  `stockbee-exhaustion-hammer-screener`, `downtrend-duration-analyzer`, `pair-trade-screener`
  – FMP price history only: swap in a CSE client like `cse-vcp-screener` does.
- `ftd-detector`, `ibd-distribution-day-monitor`, `market-top-detector` – need index volume;
  ASPI history has closes only, so record daily market turnover (`marketSummery`) in the cache
  and these become usable after a few months.
- `exposure-coach` – works once breadth (done) and uptrend feed it; drop the 13F input.

**B. Needs a fundamentals source first**
value-dividend-screener, dividend-growth-pullback-screener, dividend-growth-ranker,
kanchi-dividend-sop/review-monitor, canslim-screener, us-undervalued-growth-screener,
earnings-trade-analyzer, pead-screener. Options: CSE announcements (`approvedAnnouncement`
lists dividends, rights, subdivisions; financials are PDFs), a paid Sri Lankan data vendor,
or a hand-maintained CSV for a watchlist.

**C. Not applicable / replace**
options-strategy-advisor, futures-position-sizer, cot-contrarian-detector,
institutional-flow-tracker, parabolic-short-trade-planner, us-market-bubble-detector,
kanchi-dividend-us-tax-accounting, earnings-calendar and economic-calendar-fetcher (replace with
CSE announcements and the CBSL calendar), macro-regime-detector (rebuild on CBSL rates, LKR,
T-bill yields), portfolio-manager (Sri Lankan brokers have no public API: use CSV import).

## Install

```bash
# from the repository root (the CSE skills live next to the upstream ones)
pip install requests pandas scipy
python3 skills/cse-market-breadth/scripts/run_cse_breadth.py --upstream .
python3 skills/cse-vcp-screener/scripts/screen_cse_vcp.py --upstream . --no-refresh
```
For Claude Code, copy `skills/cse-*` together with `skills/market-breadth-analyzer` and
`skills/vcp-screener` into `~/.claude/skills/` (the wrappers find them there).

Run the daily refresh after the CSE close (14:30 Colombo) on trading days. Tests:
`python3 -m pytest skills/cse-data/scripts/tests`.

Not investment advice; these tools never place orders.
