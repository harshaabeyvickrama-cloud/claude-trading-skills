#!/usr/bin/env python3
"""
CSE (Colombo Stock Exchange) data adapter.

Uses the public JSON endpoints behind https://www.cse.lk (the same ones the
website calls). They are undocumented: no API key, no published terms or SLA,
and they may change without notice. Be polite: one request at a time with a
small delay, and use the local cache so a daily run only refetches what changed.

What the endpoints give (verified 2026-12-13):
  POST /api/tradeSummary                      -> every listed security, today's quote
                                                 (open/high/low/close, volume, turnover, mkt cap)
  POST /api/companyChartDataByStock           -> daily bars for one stock, stockId=<id>, period=5
       {h, l, p=close, q=share volume, t=epoch ms at Colombo midnight}; NO open; max ~1 year
  POST /api/chartData chartId=1 period=5      -> ASPI daily closes, ~1 year
  POST /api/aspiData, /api/snpData            -> ASPI / S&P SL20 latest value
  POST /api/allSectors                        -> S&P/CSE industry group indices, latest values
  POST /api/companyInfoSummery symbol=<sym>   -> company profile, beta, 52w hi/lo

Because history is capped at ~1 year, the cache MERGES new bars into what it
already has, so history grows past one year if you refresh at least every few
months.

Bars are returned FMP-shaped ({date, open, high, low, close, volume}) so the
upstream claude-trading-skills calculators can consume them unchanged. CSE does
not publish a daily open in the history endpoint; `open` is set to the previous
close (and to the real open for the current day when tradeSummary has it).

Prices are NOT adjusted for splits, bonus issues or rights issues. Treat any
large overnight gap with care (see `find_suspect_gaps`).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

BASE_URL = "https://www.cse.lk/api/"
COLOMBO = timezone(timedelta(hours=5, minutes=30))
DEFAULT_CACHE = Path(os.environ.get("CSE_CACHE_DIR", Path.home() / ".cache" / "cse-trading"))
TIMEOUT = 30
REQUEST_DELAY = float(os.environ.get("CSE_REQUEST_DELAY", "0.25"))
USER_AGENT = "cse-trading-skills/0.1 (personal research)"

# Share classes: N = voting ordinary, X = non-voting ordinary, U = units, R = rights.
DEFAULT_CLASSES = ("N0000", "X0000")


class CSEError(RuntimeError):
    pass


def _post(endpoint: str, data: dict | None = None, retries: int = 3):
    last = None
    for attempt in range(retries):
        try:
            resp = requests.post(
                BASE_URL + endpoint,
                data=data or {},
                timeout=TIMEOUT,
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            )
            if resp.status_code == 200:
                return resp.json()
            last = f"HTTP {resp.status_code}"
        except (requests.RequestException, ValueError) as exc:
            last = str(exc)
        time.sleep(1.5 * (attempt + 1))
    raise CSEError(f"{endpoint} failed after {retries} attempts: {last}")


def colombo_date(epoch_ms: float) -> str:
    return datetime.fromtimestamp(epoch_ms / 1000, COLOMBO).strftime("%Y-%m-%d")


# --------------------------------------------------------------------------- live endpoints


def fetch_universe(classes=DEFAULT_CLASSES) -> list[dict]:
    """Today's quote for every listed security (filtered by share class)."""
    rows = _post("tradeSummary").get("reqTradeSummery") or []
    if not rows:
        raise CSEError("tradeSummary returned no securities")
    out = []
    for r in rows:
        sym = r.get("symbol") or ""
        if classes and sym.split(".")[-1] not in classes:
            continue
        out.append(
            {
                "id": r.get("id"),
                "symbol": sym,
                "name": r.get("name"),
                "price": r.get("price") or r.get("closingPrice"),
                "previousClose": r.get("previousClose"),
                "open": r.get("open"),
                "high": r.get("high"),
                "low": r.get("low"),
                "change": r.get("change"),
                "changePercent": r.get("percentageChange"),
                "volume": r.get("sharevolume"),
                "trades": r.get("tradevolume"),
                "turnover": r.get("turnover"),
                "marketCap": r.get("marketCap"),
                "lastTradedDate": colombo_date(r["lastTradedTime"])
                if r.get("lastTradedTime")
                else None,
            }
        )
    return out


def fetch_stock_bars(stock_id: int) -> list[dict]:
    """~1 year of daily bars, chronological, FMP field names."""
    raw = (
        _post("companyChartDataByStock", {"stockId": stock_id, "period": 5}).get("chartData") or []
    )
    bars = []
    prev_close = None
    for b in sorted(raw, key=lambda x: x.get("t") or 0):
        close = b.get("p")
        if not close or not b.get("t"):
            continue
        bars.append(
            {
                "date": colombo_date(b["t"]),
                "open": b.get("o") or prev_close or close,
                "high": b.get("h") or close,
                "low": b.get("l") or close,
                "close": close,
                "volume": b.get("q") or 0,
            }
        )
        prev_close = close
    return _dedupe(bars)


def fetch_aspi_history() -> list[dict]:
    """~1 year of ASPI daily closes, chronological, FMP-shaped (OHLC all = close)."""
    raw = _post("chartData", {"symbol": "ASPI", "chartId": 1, "period": 5}) or []
    bars = [
        {
            "date": colombo_date(r["d"]),
            "open": r["v"],
            "high": r["v"],
            "low": r["v"],
            "close": r["v"],
            "volume": 0,
        }
        for r in raw
        if r.get("d") and r.get("v")
    ]
    return _dedupe(bars)


def fetch_index_snapshot() -> dict:
    aspi = _post("aspiData")
    snp = _post("snpData")
    return {
        "ASPI": {
            "value": aspi.get("value"),
            "changePercent": aspi.get("percentage"),
            "date": colombo_date(aspi["timestamp"]) if aspi.get("timestamp") else None,
        },
        "SPSL20": {
            "value": snp.get("value"),
            "changePercent": snp.get("percentage"),
            "date": colombo_date(snp["timestamp"]) if snp.get("timestamp") else None,
        },
    }


def fetch_sectors() -> list[dict]:
    return [
        {
            "code": s.get("symbol"),
            "name": s.get("name"),
            "index": s.get("indexName"),
            "value": s.get("indexValue"),
            "changePercent": s.get("percentage"),
            "turnover": s.get("sectorTurnoverToday"),
        }
        for s in (_post("allSectors") or [])
    ]


def _dedupe(bars: list[dict]) -> list[dict]:
    by_date = {}
    for b in bars:
        by_date[b["date"]] = b  # last write for a date wins
    return [by_date[d] for d in sorted(by_date)]


# --------------------------------------------------------------------------- cache


class CSECache:
    """CSV-per-symbol cache. History is merged, so it grows past the API's 1-year cap."""

    FIELDS = ["date", "open", "high", "low", "close", "volume"]

    def __init__(self, root: Path = DEFAULT_CACHE):
        self.root = Path(root)
        (self.root / "bars").mkdir(parents=True, exist_ok=True)

    def _path(self, symbol: str) -> Path:
        return self.root / "bars" / f"{symbol}.csv"

    def load(self, symbol: str) -> list[dict]:
        p = self._path(symbol)
        if not p.exists():
            return []
        with p.open() as fh:
            return [
                {"date": r["date"], **{k: float(r[k]) for k in self.FIELDS[1:]}}
                for r in csv.DictReader(fh)
            ]

    def save(self, symbol: str, bars: list[dict]) -> None:
        with self._path(symbol).open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=self.FIELDS)
            w.writeheader()
            for b in bars:
                w.writerow({k: b[k] for k in self.FIELDS})

    def merge(self, symbol: str, new_bars: list[dict]) -> list[dict]:
        merged = _dedupe(self.load(symbol) + new_bars)
        self.save(symbol, merged)
        return merged

    def write_json(self, name: str, obj) -> None:
        (self.root / name).write_text(json.dumps(obj, indent=1))

    def read_json(self, name: str):
        p = self.root / name
        return json.loads(p.read_text()) if p.exists() else None


def refresh(
    cache: CSECache,
    classes=DEFAULT_CLASSES,
    symbols: list[str] | None = None,
    max_age_hours: float = 6.0,
    verbose: bool = True,
) -> dict:
    """Refresh universe, ASPI and per-stock bars into the cache. Returns a run summary."""
    meta = cache.read_json("meta.json") or {}
    universe = fetch_universe(classes)
    if symbols:
        wanted = set(symbols)
        universe = [u for u in universe if u["symbol"] in wanted]
    cache.write_json("universe.json", universe)
    aspi = cache.merge("ASPI", fetch_aspi_history())

    fetched, skipped, failed = 0, 0, []
    now = time.time()
    last = meta.get("last_fetch", {})
    for i, u in enumerate(universe, 1):
        sym = u["symbol"]
        if now - last.get(sym, 0) < max_age_hours * 3600 and cache.load(sym):
            skipped += 1
            continue
        try:
            bars = fetch_stock_bars(u["id"])
            # Overlay today's real open/high/low/close from tradeSummary when it is newer.
            if u.get("lastTradedDate") and u.get("price") and u.get("volume"):
                today = {
                    "date": u["lastTradedDate"],
                    "open": u.get("open") or u["price"],
                    "high": u.get("high") or u["price"],
                    "low": u.get("low") or u["price"],
                    "close": u["price"],
                    "volume": u["volume"],
                }
                if not bars or bars[-1]["date"] <= today["date"]:
                    bars = _dedupe(bars + [today])
            cache.merge(sym, bars)
            last[sym] = now
            fetched += 1
        except CSEError as exc:
            failed.append({"symbol": sym, "error": str(exc)})
        if verbose and i % 25 == 0:
            print(f"  {i}/{len(universe)} symbols...", file=sys.stderr)
        time.sleep(REQUEST_DELAY)

    meta["last_fetch"] = last
    meta["last_refresh_utc"] = datetime.now(timezone.utc).isoformat()
    meta["aspi_last_date"] = aspi[-1]["date"] if aspi else None
    cache.write_json("meta.json", meta)
    return {
        "universe": len(universe),
        "fetched": fetched,
        "skipped_fresh": skipped,
        "failed": failed,
        "aspi_last_date": meta["aspi_last_date"],
        "cache": str(cache.root),
    }


def find_suspect_gaps(bars: list[dict], threshold_pct: float = 35.0) -> list[dict]:
    """Day-over-day close moves beyond threshold: likely splits/bonus/rights, not real moves."""
    out = []
    for a, b in zip(bars, bars[1:]):
        if a["close"] > 0:
            chg = (b["close"] / a["close"] - 1) * 100
            if abs(chg) >= threshold_pct:
                out.append({"date": b["date"], "change_pct": round(chg, 1)})
    return out


def adjust_for_corporate_actions(
    bars: list[dict], threshold_pct: float = 30.0, min_price: float = 1.0
) -> tuple[list[dict], list[dict]]:
    """Back-adjust history across day-over-day jumps CSE's price bands make implausible.

    CSE halts individual stocks well before a 30% one-day move, so a bigger close-to-close
    jump is almost always a split, bonus, rights or consolidation. Earlier prices are
    multiplied by the observed ratio (volume divided by it). This is a heuristic: it uses
    the observed ratio, not the announced terms. Penny stocks (< min_price) are left alone
    because one tick there is often > 30%.
    Returns (adjusted_bars, adjustments).
    """
    if len(bars) < 2:
        return bars, []
    out = [dict(b) for b in bars]
    adjustments = []
    for i in range(len(out) - 1, 0, -1):
        prev, cur = out[i - 1]["close"], out[i]["close"]
        if prev <= 0 or min(prev, cur) < min_price:
            continue
        ratio = cur / prev
        if abs(ratio - 1) * 100 < threshold_pct:
            continue
        for j in range(i):
            for k in ("open", "high", "low", "close"):
                out[j][k] = out[j][k] * ratio
            out[j]["volume"] = out[j]["volume"] / ratio
        adjustments.append({"date": out[i]["date"], "ratio": round(ratio, 4)})
    return out, adjustments


def main():
    ap = argparse.ArgumentParser(description="Refresh the local CSE price cache")
    ap.add_argument("--cache-dir", default=str(DEFAULT_CACHE))
    ap.add_argument("--symbols", nargs="*", help="Only these symbols (e.g. JKH.N0000)")
    ap.add_argument(
        "--include-units-rights", action="store_true", help="Also U0000/R0000 securities"
    )
    ap.add_argument(
        "--max-age-hours", type=float, default=6.0, help="Skip symbols fetched more recently"
    )
    args = ap.parse_args()
    classes = DEFAULT_CLASSES + (("U0000", "R0000") if args.include_units_rights else ())
    summary = refresh(CSECache(Path(args.cache_dir)), classes, args.symbols, args.max_age_hours)
    print(json.dumps(summary, indent=1))
    if summary["failed"] and summary["fetched"] == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
