#!/usr/bin/env python3
"""
One command: refresh CSE cache -> build breadth CSVs -> score them with the
UNMODIFIED upstream market-breadth-analyzer (served from a throwaway localhost
HTTP server, because the analyzer reads its CSVs over HTTP).

  python3 run_cse_breadth.py --upstream /path/to/claude-trading-skills --output-dir reports/cse
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "cse-data" / "scripts"))
from build_cse_breadth import build  # noqa: E402
from cse_client import DEFAULT_CACHE, CSECache, refresh  # noqa: E402


def find_analyzer(upstream: str | None) -> Path:
    candidates = []
    if upstream:
        candidates.append(Path(upstream) / "skills" / "market-breadth-analyzer")
    candidates += [
        Path.home() / ".claude" / "skills" / "market-breadth-analyzer",
        HERE.parents[1] / "market-breadth-analyzer",  # same skills/ directory (repo checkout)
        HERE.parents[3] / "claude-trading-skills" / "skills" / "market-breadth-analyzer",
    ]
    for c in candidates:
        if (c / "scripts" / "market_breadth_analyzer.py").exists():
            return c / "scripts" / "market_breadth_analyzer.py"
    raise SystemExit(
        "ERROR: market-breadth-analyzer not found; pass --upstream <claude-trading-skills checkout>"
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--upstream", help="Path to a claude-trading-skills checkout")
    ap.add_argument("--cache-dir", default=str(DEFAULT_CACHE))
    ap.add_argument("--output-dir", default="reports/cse-breadth")
    ap.add_argument("--ma", default="auto", choices=["auto", "50", "200"])
    ap.add_argument("--min-turnover", type=float, default=0.0)
    ap.add_argument("--no-refresh", action="store_true", help="Use the cache as is")
    ap.add_argument("--run-id", default=None)
    args = ap.parse_args()

    cache = CSECache(Path(args.cache_dir))
    if not args.no_refresh:
        print("Refreshing CSE cache...", file=sys.stderr)
        print(json.dumps(refresh(cache), indent=1), file=sys.stderr)

    out = Path(args.output_dir).resolve()
    data_dir = out / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    df, summary, info = build(cache, args.ma, args.min_turnover)
    df.to_csv(data_dir / "market_breadth_data.csv", index=False)
    summary.to_csv(data_dir / "market_breadth_summary.csv", index=False)
    (data_dir / "cse_breadth_info.json").write_text(json.dumps(info, indent=1))

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    handler = functools.partial(Quiet, directory=str(data_dir))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        cmd = [
            sys.executable,
            str(find_analyzer(args.upstream)),
            "--detail-url",
            f"http://127.0.0.1:{port}/market_breadth_data.csv",
            "--summary-url",
            f"http://127.0.0.1:{port}/market_breadth_summary.csv",
            "--output-dir",
            str(out),
        ]
        if args.run_id:
            cmd += ["--run-id", args.run_id]
        rc = subprocess.call(cmd)
    finally:
        server.shutdown()

    # Append a CSE footer to the newest markdown report so readers know what was swapped.
    reports = sorted(out.glob("market_breadth_*.md"))
    if reports:
        with reports[-1].open("a") as fh:
            fh.write(
                "\n\n---\n## CSE adaptation\n"
                f"- Universe: {info['stocks_in_universe']} CSE ordinary shares (N/X classes); "
                f"{info['above_latest']}/{info['eligible_latest']} above their {info['sma_window']}-day SMA on {info['end']}.\n"
                f"- Breadth = % above **{info['sma_window']}-day SMA**; 'long MA' = EMA{info['long_ema_span']} of that "
                "(labelled 200MA above for schema compatibility).\n"
                "- 'S&P 500' above means the **ASPI**.\n"
                f"- History: {info['sessions']} breadth sessions ({info['start']} to {info['end']}); CSE serves ~1 year, "
                "so percentile and cycle components rest on a short sample until the cache grows.\n"
                f"- CSE prices are unadjusted; {len(info['corporate_action_adjusted'])} stocks with >30% one-day jumps "
                "(splits, bonus, rights) were back-adjusted by the observed ratio.\n"
            )
        print(f"\nReport: {reports[-1]}")
    sys.exit(rc)


if __name__ == "__main__":
    main()
