"""DIV1 check: why the AURUM-only run's 2020 dividend gain is gone by 2024.
Re-runs HON-H2-X3 and DIV1-H2-X3-AURUM with their logged settings and saves
both trade lists, so they can be compared trade for trade. Run from src/backend."""
import json, os, sys
from multiprocessing import Pool
sys.path.insert(0, ".")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_trials

def go(tid):
    trials = {}
    for f in ("trials_honest.json", "trials_div1.json"):
        for t in json.load(open(os.path.join(HERE, f), encoding="utf-8")):
            trials[t["id"]] = t
    from app.backtest import engine
    real = engine.run_backtest
    box = {}
    def cap(**kw):
        box["r"] = real(**kw)
        return box["r"]
    engine.run_backtest = cap
    run_trials.run(trials[tid])
    r = box["r"]
    out = os.path.join(HERE, f"aurum_diff_{tid}.json")
    weeks = [w for k in ("decisions", "weeks", "weekly_log", "log") if isinstance(r.get(k), list) for w in r[k]]
    json.dump({"keys": list(r.keys()), "weeks": [w for w in weeks if "2024-01-01" <= str(w.get("week_end", "")) <= "2024-02-29"], "trades": r["trades"], "curve": r["equity_curve"]}, open(out, "w"), default=str)
    return tid

if __name__ == "__main__":
    with Pool(2) as p:
        print(p.map(go, ["HON-H2-X3", "DIV1-H2-X3-AURUM"]))
