"""Record every name that reached the buy stage (ranks 1-15 that survived the
technical veto, before caps) in the honest H2-X3 run, from 2016 on. These are
the only stock-quarters whose pledging data a P1 (pledge veto) test needs.

Usage (from src/backend):  py -3.14 ../../research/shortlist_capture.py
Writes research/pledge_targets.csv (symbol, first_week, last_week, weeks) and
research/pledge_target_weeks.csv (symbol, week): every shortlist week.
"""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, ".")
import pandas as pd  # noqa: E402

from app.backtest import engine  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FROM = dt.date(2015, 12, 31)       # NSE shareholding XBRL starts Dec 2015

seen: dict[str, list[dt.date]] = {}
week = {"d": None}
real_regime = engine.strategy.decide_regime
real_caps = engine.strategy.apply_caps


def regime(weekly_slice, filt):
    week["d"] = weekly_slice.index[-1].date()
    return real_regime(weekly_slice, filt)


def caps(survivors, held, micro, **kw):
    if week["d"] and week["d"] >= FROM:
        for r in survivors:
            seen.setdefault(r.symbol, []).append(week["d"])
    return real_caps(survivors, held, micro, **kw)


engine.strategy.decide_regime = regime
engine.strategy.apply_caps = caps

trial = next(t for t in json.load(open(os.path.join(HERE, "trials_honest.json")))
             if t["id"] == "HON-H2-X3")
base = json.load(open("app/data/backtest/runs/20261115-073613.json"))["request"]
kw = dict(index_id=base["index_id"], filter_id=base["filter_id"], formula=base["formula"],
          starting_capital=base["starting_capital"],
          position_weight_pct=base["position_weight_pct"],
          stop_multiplier=base["stop_multiplier"], cost_bps=base["cost_bps"],
          slippage_bps=base["slippage_bps"], cash_yield_pct=base["cash_yield_pct"],
          benchmark_id=base["benchmark_id"], apply_tax=base["apply_tax"])
kw.update({k: v for k, v in trial.items() if k not in ("id", "test", "note")})
kw["start"] = dt.date.fromisoformat(kw["start"])
kw["end"] = dt.date.fromisoformat(kw["end"])   # the declared window end
r = engine.run_backtest(**kw)
print("cagr", r["metrics"]["cagr_pct"])

rows = [{"symbol": s, "first_week": min(d).isoformat(), "last_week": max(d).isoformat(),
         "weeks": len(d)} for s, d in sorted(seen.items())]
pd.DataFrame(rows).to_csv(os.path.join(HERE, "pledge_targets.csv"), index=False)
pd.DataFrame([{"symbol": s, "week": d.isoformat()} for s, ds in sorted(seen.items())
              for d in sorted(set(ds))]).to_csv(os.path.join(HERE, "pledge_target_weeks.csv"),
                                                 index=False)
print(len(rows), "symbols,", sum(x["weeks"] for x in rows), "symbol-weeks")
