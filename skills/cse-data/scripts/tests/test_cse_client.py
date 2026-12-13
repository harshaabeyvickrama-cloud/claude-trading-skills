import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cse_client import _dedupe, adjust_for_corporate_actions, find_suspect_gaps  # noqa: E402


def bar(d, c, v=1000):
    return {"date": d, "open": c, "high": c, "low": c, "close": c, "volume": v}


def test_dedupe_last_wins_and_sorted():
    out = _dedupe([bar("2026-01-02", 2), bar("2026-01-01", 1), bar("2026-01-02", 3)])
    assert [b["date"] for b in out] == ["2026-01-01", "2026-01-02"]
    assert out[1]["close"] == 3


def test_split_is_back_adjusted():
    bars = [bar("2026-01-01", 100), bar("2026-01-02", 102), bar("2026-01-05", 10.3)]
    adj, events = adjust_for_corporate_actions(bars)
    assert len(events) == 1 and events[0]["date"] == "2026-01-05"
    assert abs(adj[1]["close"] - 10.3) < 1e-9
    assert abs(adj[0]["volume"] - 1000 / (10.3 / 102)) < 1e-6


def test_normal_moves_and_penny_stocks_untouched():
    bars = [
        bar("2026-01-01", 100),
        bar("2026-01-02", 110),
        bar("2026-01-05", 0.5),
        bar("2026-01-06", 0.8),
    ]
    adj, events = adjust_for_corporate_actions(bars)
    assert events == []  # +10% is a normal move; anything touching a sub-LKR 1 price is left alone
    assert adj == bars
    assert find_suspect_gaps(bars[:2]) == []
