"""Record every name the champion shortlists (ranks 1..15, before the veto)
over a window, so fundamentals need only be collected for those names."""
import datetime as dt, json, sys
sys.path.insert(0, ".")
from app.backtest import engine
from app.domain import strategy

BASE = json.load(open("app/data/backtest/runs/20261115-073613.json"))["request"]
seen: dict[str, str] = {}
_orig = strategy.evaluate_technical

def spy(shortlist, prices, *a, **k):
    for r in shortlist:
        seen.setdefault(r.symbol, "")
    return _orig(shortlist, prices, *a, **k)

strategy.evaluate_technical = spy
engine.strategy.evaluate_technical = spy
kw = {k: BASE[k] for k in ("universe_id", "index_id", "filter_id", "formula", "starting_capital",
      "position_weight_pct", "stop_multiplier", "cost_bps", "slippage_bps", "cash_yield_pct",
      "benchmark_id", "apply_tax")}
r = engine.run_backtest(**kw, start=dt.date.fromisoformat(sys.argv[1]),
                        end=dt.date.fromisoformat(sys.argv[2]))
bought = sorted({t["symbol"] for t in r["trades"] if t["side"] == "buy"})
out = {"start": sys.argv[1], "end": sys.argv[2], "shortlisted": sorted(seen), "bought": bought}
json.dump(out, open(sys.argv[3], "w"), indent=1)
print(len(seen), "shortlisted;", len(bought), "bought")
