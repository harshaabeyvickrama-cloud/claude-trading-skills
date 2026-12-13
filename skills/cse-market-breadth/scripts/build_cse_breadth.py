#!/usr/bin/env python3
"""
Build a CSE breadth dataset in the exact schema the upstream
`market-breadth-analyzer` skill reads (TraderMonty's market_breadth_data.csv
and market_breadth_summary.csv), from the local CSE cache.

Method mirrors tradermonty/market-breadth-analysis:
  Breadth_Index_Raw  = share of MA-eligible CSE stocks closing above their N-day SMA
  long EMA / 8 EMA   = ewm(adjust=False) of the raw index
  trend              = hysteresis on the long EMA slope (threshold 0.001)
  peaks/troughs      = scipy find_peaks on the long EMA
  Bearish_Signal     = trend == -1 and 8EMA < long EMA
  "S&P500_Price"     = ASPI close (column name kept for schema compatibility)

CSE history from the exchange is capped at ~1 year, so a 200-day SMA leaves only
~40 days of breadth. Default `--ma auto` uses the 200-day SMA once the cache
holds >= 400 sessions and the 50-day SMA (with Monty's 50-day parameters:
EMA span 50, peak distance 30, prominence 0.02) until then. The column names
stay "200MA" either way because that is what the analyzer reads; the report
footer and the JSON sidecar state which MA was used.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.signal import find_peaks

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "cse-data" / "scripts"))
from cse_client import DEFAULT_CACHE, CSECache, adjust_for_corporate_actions  # noqa: E402

PARAMS = {
    200: {"span": 200, "distance": 50, "prominence": 0.015},
    50: {"span": 50, "distance": 30, "prominence": 0.02},
}
SHORT_SPAN = 8
TROUGH_THRESHOLD = 0.4
MAX_FFILL_DAYS = 5  # carry an untraded stock's last close for up to a week
MIN_MEDIAN_TURNOVER = 0.0  # LKR; raise to drop untradeable names from breadth


def trend_with_hysteresis(series: pd.Series, threshold: float = 0.001) -> list[int]:
    trend, cur = [0] * len(series), 0
    for i in range(1, len(series)):
        diff = series.iloc[i] - series.iloc[i - 1]
        if cur <= 0 and diff > threshold:
            cur = 1
        elif cur >= 0 and diff < -threshold:
            cur = -1
        trend[i] = cur
    return trend


def load_closes(cache: CSECache, min_turnover: float) -> tuple[pd.DataFrame, pd.Series]:
    universe = cache.read_json("universe.json") or []
    if not universe:
        raise SystemExit("ERROR: cache has no universe.json; run cse_client.py first")
    aspi = pd.DataFrame(cache.load("ASPI"))
    if aspi.empty:
        raise SystemExit("ERROR: no ASPI history in cache")
    aspi_close = aspi.set_index(pd.to_datetime(aspi["date"]))["close"]

    closes = {}
    adjusted = {}
    for u in universe:
        bars = cache.load(u["symbol"])
        if not bars:
            continue
        bars, adj = adjust_for_corporate_actions(bars)
        if adj:
            adjusted[u["symbol"]] = adj
        df = pd.DataFrame(bars)
        df.index = pd.to_datetime(df["date"])
        if min_turnover > 0 and (df["close"] * df["volume"]).tail(60).median() < min_turnover:
            continue
        closes[u["symbol"]] = df["close"]
    frame = pd.DataFrame(closes)
    # Use the ASPI's sessions as the trading calendar.
    frame = frame.reindex(aspi_close.index).ffill(limit=MAX_FFILL_DAYS)
    return frame, aspi_close, adjusted


def build(cache: CSECache, ma: str = "auto", min_turnover: float = MIN_MEDIAN_TURNOVER):
    closes, aspi, adjusted = load_closes(cache, min_turnover)
    window = (200 if len(closes) >= 400 else 50) if ma == "auto" else int(ma)
    p = PARAMS[window]

    sma = closes.rolling(window).mean()
    eligible = sma.notna() & closes.notna()
    above = (closes > sma).astype(float).where(eligible)
    raw = above.mean(axis=1)
    keep = raw.notna()
    raw, aspi, above, eligible = raw[keep], aspi[keep], above[keep], eligible[keep]
    if len(raw) < 20:
        raise SystemExit(
            f"ERROR: only {len(raw)} breadth sessions with a {window}-day SMA; need >= 20"
        )

    long_ema = raw.ewm(span=p["span"], adjust=False).mean()
    short_ema = raw.ewm(span=SHORT_SPAN, adjust=False).mean()
    trend = pd.Series(trend_with_hysteresis(long_ema), index=raw.index)
    peaks, _ = find_peaks(long_ema, distance=p["distance"], prominence=p["prominence"])
    troughs, _ = find_peaks(-long_ema, distance=p["distance"], prominence=p["prominence"])
    below = short_ema[short_ema < TROUGH_THRESHOLD]
    troughs_below = (
        find_peaks(-below, prominence=0.02)[0] if len(below) >= 2 else np.array([], dtype=int)
    )

    df = pd.DataFrame(index=raw.index)
    df["Date"] = raw.index.strftime("%Y-%m-%d")
    df["S&P500_Price"] = aspi.round(2)
    df["Breadth_Index_Raw"] = raw.round(4)
    df["Breadth_Index_200MA"] = long_ema.round(4)
    df["Breadth_Index_8MA"] = short_ema.round(4)
    df["Breadth_200MA_Trend"] = trend
    df["Bearish_Signal"] = (trend == -1) & (short_ema < long_ema)
    df["Is_Peak"] = False
    df["Is_Trough"] = False
    df["Is_Trough_8MA_Below_04"] = False
    df.iloc[peaks, df.columns.get_loc("Is_Peak")] = True
    df.iloc[troughs, df.columns.get_loc("Is_Trough")] = True
    for i in troughs_below:
        df.loc[below.index[i], "Is_Trough_8MA_Below_04"] = True
    df["Eligible_Count_200"] = eligible.sum(axis=1).astype(int)
    df["Above_Count_200"] = above.fillna(0).sum(axis=1).astype(int)

    summary = pd.DataFrame(
        {
            "Metric": [
                "Average Peaks (200MA)",
                "Average Troughs (8MA < 0.4)",
                "Total Peaks Count",
                "Total Troughs Count",
                "Total Troughs (8MA < 0.4) Count",
                "Analysis Period Start",
                "Analysis Period End",
                "Total Trading Days",
            ],
            "Value": [
                f"{long_ema.iloc[peaks].mean() if len(peaks) else 0.0:.3f}",
                f"{below.iloc[troughs_below].mean() if len(troughs_below) else 0.0:.3f}",
                len(peaks),
                len(troughs),
                len(troughs_below),
                df["Date"].iloc[0],
                df["Date"].iloc[-1],
                len(df),
            ],
        }
    )
    info = {
        "market": "CSE (Colombo Stock Exchange)",
        "benchmark": "ASPI (in the S&P500_Price column)",
        "sma_window": window,
        "long_ema_span": p["span"],
        "short_ema_span": SHORT_SPAN,
        "stocks_in_universe": int(closes.shape[1]),
        "eligible_latest": int(df["Eligible_Count_200"].iloc[-1]),
        "above_latest": int(df["Above_Count_200"].iloc[-1]),
        "sessions": len(df),
        "start": df["Date"].iloc[0],
        "end": df["Date"].iloc[-1],
        "min_median_turnover_lkr": min_turnover,
        "corporate_action_adjusted": adjusted,
        "note": "CSE prices are unadjusted; jumps > 30% were back-adjusted by the observed ratio (heuristic).",
    }
    return df, summary, info


def main():
    ap = argparse.ArgumentParser(description="Build CSE breadth CSVs for market-breadth-analyzer")
    ap.add_argument("--cache-dir", default=str(DEFAULT_CACHE))
    ap.add_argument("--out-dir", default="reports/cse-breadth-data")
    ap.add_argument("--ma", default="auto", choices=["auto", "50", "200"])
    ap.add_argument(
        "--min-turnover",
        type=float,
        default=MIN_MEDIAN_TURNOVER,
        help="Drop stocks whose 60-day median daily turnover (LKR) is below this",
    )
    args = ap.parse_args()
    df, summary, info = build(CSECache(Path(args.cache_dir)), args.ma, args.min_turnover)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "market_breadth_data.csv", index=False)
    summary.to_csv(out / "market_breadth_summary.csv", index=False)
    (out / "cse_breadth_info.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


if __name__ == "__main__":
    main()
