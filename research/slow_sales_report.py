"""CAP1 slow-sales diagnostic (19 Dec 2026). Run from src/backend:

    py -3.14 ../../research/slow_sales_report.py CAP1D-10L-P1 [more ids]

For every sale the engine listed in capacity.slow_sells (more than 5 sessions,
or still open at the end), rebuild the sale day by day from the NSE bhavcopy
store, using the same capacity rule as the engine: participation % of
min(day traded value, median traded value of the 20 sessions up to the
decision Friday). Reports trading gaps against the market calendar,
zero-volume days, the price path while exposed, the reconstructed average
sale price against the trigger day's fill, and whether the stock's bars end
soon after (delisting, merger or rename).

Approximation: the engine does not record the quantity, so it is rebuilt from
start_value / trigger-day fill. For rank exits the trigger fill is that day's
open less slippage, as in the engine. For stops the stop price isn't recorded;
the trigger day's open, capped at its close, is used and the row is marked
"stop~".
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, ".")
from app.backtest import config as bt_config, price_store  # noqa: E402

LOG = Path("../../research/trial_log.jsonl")
DATA_END = dt.date(2026, 7, 17)


def rows(ids):
    out = {}
    for line in LOG.read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        if d["id"] in ids:
            out[d["id"]] = d
    return out


def market_days(lo, hi):
    """Trading days from the NIFTY 500 bars (the run's index)."""
    for src in (bt_config.NSE_PRICES_DIR, None):     # index bars may live in either store
        price_store.set_source(src)
        df = price_store.load("^CRSLDX")
        price_store.set_source(bt_config.NSE_PRICES_DIR)
        if df is not None and not df.empty:
            return [d for d in df.index.date if lo <= d <= hi]
    return None


def analyse(run, s):
    pct = run["settings"]["capacity"]["participation_pct"] / 100
    window = run["settings"]["capacity"]["median_window"]
    slip = run["settings"]["slippage_bps"] / 1e4
    sym = s["symbol"]
    df = price_store.load(f"{sym}.NS")
    started = dt.date.fromisoformat(s["started"])
    last = dt.date.fromisoformat(s["last_day"])
    friday = started - dt.timedelta(days=(started.weekday() - 4) % 7 or 7) \
        if started.weekday() != 4 else started
    hist = df[df.index.date <= friday].tail(window)
    med = float((hist["close"] * hist["volume"]).median())
    span = df[(df.index.date >= started)]
    day0 = span.iloc[0]
    if s["reason"] == "stop_hit":
        fill0 = min(float(day0["open"]), float(day0["close"])) * (1 - slip)
    else:
        fill0 = float(day0["open"]) * (1 - slip)
    qty = s["start_value"] / fill0
    left, got, days, zero_vol, path = qty, 0.0, 0, 0, []
    for ts, r in span.iterrows():
        day = ts.date()
        if day > last and s["done"]:
            break
        tv = float(r["close"] * r["volume"])
        cap = pct * max(0.0, min(tv, med))
        fill = fill0 if day == started else float(r["open"]) * (1 - slip)
        q = min(left, math.floor(cap / fill)) if fill > 0 else 0
        if r["volume"] <= 0:
            zero_vol += 1
        left -= q
        got += q * fill
        days += 1
        path.append((day.isoformat(), round(float(r["open"]), 2), round(tv / 1e5, 2),
                     round(q * fill / 1e5, 3)))
        if left < 1:
            break
    mkt = market_days(started, min(last, DATA_END))
    have = set(span.index.date)
    missing = [d for d in (mkt or []) if d not in have] if mkt else None
    bars_end = df.index.date[-1]
    sold_value = got + (left * float(span.iloc[min(days, len(span)) - 1]["close"]) if left >= 1 else 0)
    loss_pct = (sold_value / s["start_value"] - 1) * 100
    return {
        "symbol": sym, "reason": s["reason"] + ("~" if s["reason"] == "stop_hit" else ""),
        "started": s["started"], "last_day": s["last_day"], "sessions": s["sessions"],
        "done": s["done"], "start_value_L": round(s["start_value"] / 1e5, 2),
        "median_day_value_L": round(med / 1e5, 2),
        "days_of_capacity_needed": s["value_over_capacity"],
        "zero_capacity_sessions": s["zero_capacity_sessions"], "zero_volume_days": zero_vol,
        "market_days_missing": None if missing is None else len(missing),
        "price_move_while_selling_pct": round((float(path[-1][1]) / float(day0["open"]) - 1) * 100, 1),
        "vs_selling_all_on_trigger_day_pct": round(loss_pct, 2),
        "rupee_effect_L": round((sold_value - s["start_value"]) / 1e5, 3),
        "bars_end": bars_end.isoformat(),
        "bars_end_within_60d": (bars_end - last).days <= 60 and bars_end < DATA_END,
        "path_first_last": [path[0], path[-1]],
    }


def main(ids):
    price_store.set_source(bt_config.NSE_PRICES_DIR)
    for rid, run in rows(ids).items():
        slow = run["settings"]["capacity"] and run.get("capacity", {}).get("slow_sells", [])
        print(f"\n=== {rid}: {len(slow)} slow or open sales; "
              f"max {run['capacity']['max_sell_sessions']} sessions ===")
        for s in slow:
            print(json.dumps(analyse(run, s), ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
