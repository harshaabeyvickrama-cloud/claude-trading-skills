#!/usr/bin/env python3
"""
CSE VCP screener: runs the UNMODIFIED upstream vcp-screener (claude-trading-skills)
over Colombo Stock Exchange stocks, with the local CSE cache standing in for FMP.

What is swapped:
  * FMP client        -> CSECacheClient (quotes + daily bars from the CSE cache)
  * SPY benchmark     -> ASPI
  * US pre-filter     -> CSE pre-filter: price >= LKR --min-price and 20-day median
                         daily turnover >= LKR --min-turnover (instead of $10 / 200k shares)
  * Finviz links      -> removed; $ in the report -> LKR
  * 253-session minimum on the benchmark -> 200 (CSE only serves ~1 year, ~240 sessions;
    the 12-month RS leg then runs at half weight, as upstream does for short histories)

Everything else (trend template, VCP contraction detection, volume dry-up, pivot,
execution state, scoring) is the upstream code.

  python3 screen_cse_vcp.py --upstream /path/to/claude-trading-skills --output-dir reports/cse-vcp
  # any extra upstream flag passes through, e.g. --strict, --mode prebreakout, --top 20
"""

from __future__ import annotations

import argparse
import re
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "cse-data" / "scripts"))
from cse_client import DEFAULT_CACHE, CSECache, adjust_for_corporate_actions, refresh  # noqa: E402

BENCHMARK_MIN_ROWS = 200


def find_upstream(upstream: str | None) -> Path:
    cands = ([Path(upstream) / "skills" / "vcp-screener"] if upstream else []) + [
        Path.home() / ".claude" / "skills" / "vcp-screener",
        HERE.parents[1] / "vcp-screener",  # same skills/ directory (repo checkout)
        HERE.parents[3] / "claude-trading-skills" / "skills" / "vcp-screener",
    ]
    for c in cands:
        if (c / "scripts" / "screen_vcp.py").exists():
            return c / "scripts"
    raise SystemExit(
        "ERROR: vcp-screener not found; pass --upstream <claude-trading-skills checkout>"
    )


class CSECacheClient:
    """Duck-types the parts of FMPClient that screen_vcp.main() uses."""

    def __init__(self, cache: CSECache, min_price: float, min_turnover: float):
        self.cache = cache
        self.coverage_failures = {}
        self.calls = 0
        self.min_price = min_price
        self.min_turnover = min_turnover
        self.universe = {u["symbol"]: u for u in cache.read_json("universe.json") or []}
        self.adjustments = {}
        self._bars = {}

    def bars(self, symbol: str) -> list[dict]:
        if symbol not in self._bars:
            raw = self.cache.load(symbol)
            if symbol != "ASPI":
                raw, adj = adjust_for_corporate_actions(raw)
                if adj:
                    self.adjustments[symbol] = adj
            self._bars[symbol] = raw
        return self._bars[symbol]

    def get_sp500_constituents(self):
        return [
            {"symbol": s, "name": u.get("name") or s, "sector": "Unknown"}
            for s, u in self.universe.items()
        ]

    def get_batch_quotes(self, symbols):
        out = {}
        for sym in symbols:
            bars = self.bars(sym)
            if len(bars) < 30:
                continue
            last = bars[-1]
            year = bars[-252:]
            u = self.universe.get(sym, {})
            out[sym] = {
                "symbol": sym,
                "name": u.get("name") or sym,
                "price": last["close"],
                "yearHigh": max(b["high"] for b in year),
                "yearLow": min(b["low"] for b in year),
                "avgVolume": statistics.mean(b["volume"] for b in bars[-50:]),
                "volume": last["volume"],
                "marketCap": u.get("marketCap") or 0,
                "medianTurnover20": statistics.median(b["close"] * b["volume"] for b in bars[-20:]),
            }
        return out

    def get_historical_prices(self, symbol, days=260):
        self.calls += 1
        sym = "ASPI" if symbol == "SPY" else symbol
        bars = self.bars(sym)[-days:]
        hist = [dict(b, adjClose=b["close"]) for b in reversed(bars)]  # newest first
        return {"symbol": symbol, "historical": hist} if hist else None

    def get_api_stats(self):
        return {"cache_entries": len(self._bars), "api_calls_made": 0, "rate_limit_reached": False}


def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--upstream")
    ap.add_argument("--cache-dir", default=str(DEFAULT_CACHE))
    ap.add_argument("--no-refresh", action="store_true")
    ap.add_argument("--min-price", type=float, default=10.0, help="LKR")
    ap.add_argument(
        "--min-turnover", type=float, default=2_000_000, help="20-day median daily turnover, LKR"
    )
    ap.add_argument("--output-dir", default="reports/cse-vcp")
    ours, passthrough = ap.parse_known_args()

    cache = CSECache(Path(ours.cache_dir))
    if not ours.no_refresh:
        print("Refreshing CSE cache...", file=sys.stderr)
        refresh(cache)

    scripts = find_upstream(ours.upstream)
    sys.path.insert(0, str(scripts))
    import report_generator  # noqa: E402
    import screen_vcp  # noqa: E402

    client = CSECacheClient(cache, ours.min_price, ours.min_turnover)
    original_prefilter = screen_vcp.pre_filter_stock
    original_history_problem = screen_vcp.history_problem

    def cse_pre_filter(quote, skip_low_check=False):
        if (
            quote.get("price", 0) < client.min_price
            or quote.get("medianTurnover20", 0) < client.min_turnover
        ):
            return False, 0
        # Upstream's $10 / 200k-share floors do not fit LKR prices; satisfy them, keep the 52w rules.
        q = dict(
            quote,
            price=max(quote["price"], 10.01),
            avgVolume=max(quote.get("avgVolume") or 0, 200_001),
        )
        scale = q["price"] / quote["price"]
        q["yearHigh"], q["yearLow"] = quote["yearHigh"] * scale, quote["yearLow"] * scale
        return original_prefilter(q, skip_low_check)

    def cse_history_problem(rows, *, benchmark=False, check_values=True, min_rows=253):
        if benchmark:
            min_rows = min(min_rows, BENCHMARK_MIN_ROWS)
        return original_history_problem(
            rows, benchmark=benchmark, check_values=check_values, min_rows=min_rows
        )

    def no_finviz(_results):
        return {"strict_vcp": [], "setup_candidates": [], "breakouts_today": [], "focus": []}

    screen_vcp.FMPClient = lambda *a, **k: client
    screen_vcp.pre_filter_stock = cse_pre_filter
    screen_vcp.history_problem = cse_history_problem
    screen_vcp.report_finviz_urls = no_finviz
    report_generator.report_finviz_urls = no_finviz

    out = Path(ours.output_dir)
    before = set(out.glob("vcp_screener_*.md")) if out.exists() else set()
    sys.argv = ["screen_vcp.py", "--full-sp500", "--output-dir", str(out)] + passthrough
    try:
        screen_vcp.main()
    finally:
        for md in sorted(set(out.glob("vcp_screener_*.md")) - before):
            text = md.read_text()
            text = re.sub(r"\$(?=\d)", "LKR ", text)
            text = (
                text.replace("S&P 500 (", "CSE (").replace("SPY", "ASPI").replace("S&P 500", "ASPI")
            )
            text += (
                "\n\n---\n## CSE adaptation\n"
                f"- Universe: CSE ordinary shares (N/X classes); pre-filter price >= LKR {ours.min_price:g} and "
                f"20-day median turnover >= LKR {ours.min_turnover:,.0f}.\n"
                "- Benchmark for relative strength: ASPI. CSE serves ~1 year of history, so the 12-month RS leg "
                "uses the available ~240 sessions at half weight.\n"
                f"- {len(client.adjustments)} candidate histories had >30% one-day jumps back-adjusted "
                "(splits/bonus/rights; heuristic). Check announcements before acting.\n"
                "- CSE history has no daily open; open = previous close except the latest session.\n"
                "- Market cap is CSE's figure in LKR.\n"
            )
            md.write_text(text)
            print(f"CSE report: {md}")


if __name__ == "__main__":
    main()
