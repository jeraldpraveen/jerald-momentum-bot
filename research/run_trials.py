"""Indicator research — run declared trials and append them to the trial log.

Usage (from src/backend):
    py -3.14 ../../research/run_trials.py <trials.json>

<trials.json> is a list of {"id", "test", "note", ...engine overrides}. Every
trial inherits the baseline run's settings (the 15 Nov 2026 baseline), so a
trial differs from the champion only in what it declares. Results are appended
to research/trial_log.jsonl — failures included: the log is the multiple-testing
record, so nothing is ever deleted from it.

Training window is 2006-07-28 .. 2019-12-31. 2020-2026 is the holdout: run it
once, for the final candidate only.
"""
import datetime as dt
import json
import os
import sys
import time
from multiprocessing import Pool

sys.path.insert(0, ".")
HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "trial_log.jsonl")
BASE = json.load(open("app/data/backtest/runs/20261115-073613.json"))["request"]
DEFAULTS = dict(
    universe_id=BASE["universe_id"], index_id=BASE["index_id"], filter_id=BASE["filter_id"],
    formula=BASE["formula"], start=BASE["start"], end="2019-12-31",
    starting_capital=BASE["starting_capital"], position_weight_pct=BASE["position_weight_pct"],
    stop_multiplier=BASE["stop_multiplier"], cost_bps=BASE["cost_bps"],
    slippage_bps=BASE["slippage_bps"], cash_yield_pct=BASE["cash_yield_pct"],
    benchmark_id=BASE["benchmark_id"], apply_tax=BASE["apply_tax"],
)
META = ("id", "test", "note", "tax_rules", "config_overrides")


def run(trial: dict) -> dict:
    from app.backtest import engine
    from app.backtest import tax as tax_mod
    real_ledger = tax_mod.TaxLedger
    if trial.get("tax_rules"):
        # Stress scenario: harsher tax for THIS run only (e.g. gains treated as
        # business income at the slab rate); restored below, because a pool
        # worker goes on to run other trials.
        rules = tax_mod.TaxRules(**trial["tax_rules"])
        tax_mod.TaxLedger = lambda: real_ledger(rules=rules)
    # Research: override live config values (e.g. the portfolio caps) for THIS
    # run only; restored below, because a pool worker goes on to other trials.
    from app import config as app_config
    saved = {k: getattr(app_config, k) for k in trial.get("config_overrides", {})}
    for k, v in trial.get("config_overrides", {}).items():
        setattr(app_config, k, v)
    kw = {**DEFAULTS, **{k: v for k, v in trial.items() if k not in META}}
    kw["start"] = dt.date.fromisoformat(kw["start"])
    kw["end"] = dt.date.fromisoformat(kw["end"])
    t = time.time()
    try:
        r = engine.run_backtest(**kw)
    finally:
        tax_mod.TaxLedger = real_ledger
        for k, v in saved.items():
            setattr(app_config, k, v)
    m, ts = r["metrics"], r["trade_stats"]
    curve = {x["date"]: x["equity"] for x in r["equity_curve"]}
    year_end = {}
    for d, v in sorted(curve.items()):
        year_end[d[:4]] = v
    return {
        **{k: trial.get(k) for k in META if k != "tax_rules"},
        **({"tax_rules": trial["tax_rules"]} if trial.get("tax_rules") else {}),
        "settings": {k: (v.isoformat() if isinstance(v, dt.date) else v) for k, v in kw.items()},
        "cagr": m["cagr_pct"], "sharpe": m["sharpe"], "sortino": m["sortino"],
        "max_dd": m["max_drawdown_pct"], "dd_weeks": m["max_drawdown_weeks"],
        "bench_cagr": r["benchmark"]["cagr_pct"], "trades": ts["closed_trades"],
        "trade_win": ts["win_rate_pct"], "turnover": r["turnover"],
        "tax": r["tax"].get("total_tax_paid"), "year_end_equity": year_end,
        "ran_at": dt.datetime.now().isoformat(timespec="seconds"),
        "secs": round(time.time() - t),
        **({"reentry_stats": _reentry_stats(r["trades"])} if kw.get("reentry") is not None else {}),
        **{k: r["config"][k] for k in ("price_source", "point_in_time_universe",
                                        "delisted_exits", "pending_action_struck")
           if r["config"].get(k) not in (None, False, 0, "yfinance")},
        **({"pledge_checks": r["config"]["pledge_checks"]}
           if kw.get("pledge_veto") is not None else {}),
        **({"fundamental_checks": r["config"]["fundamental_checks"]}
           if kw.get("fundamental_filter") is not None else {}),
        **({"rebound_triggers": r["config"]["rebound_triggers"],
            "rebound_weeks_veto_off": r["config"]["rebound_weeks_veto_off"]}
           if kw.get("rebound_mode") is not None else {}),
        **({"capacity": r["config"]["capacity"]} if kw.get("capacity") is not None else {}),
        **({"dividends": r["config"]["dividends"]} if kw.get("dividends") is not None else {}),
        **({"contribution": r["config"]["contribution"],
            "nav_year_end": {x["date"][:4]: x["nav"] for x in r["equity_curve"]}}
           if kw.get("contribution") is not None else {}),
    }


def _reentry_stats(trades: list) -> dict:
    """Round trips opened by a re-entry buy: count, wins and net P&L."""
    mode, rows = {}, []
    for t in trades:
        if t["side"] == "buy":
            mode[t["symbol"]] = t["reason"]
        elif mode.get(t["symbol"]) == "reentry":
            rows.append((t["pnl"] or 0.0, t["reason"]))
    exits = {}
    for _, why in rows:
        exits[why] = exits.get(why, 0) + 1
    return {"reentry_buys": sum(1 for t in trades if t["reason"] == "reentry"),
            "closed": len(rows), "wins": sum(1 for p, _ in rows if p > 0),
            "net_pnl": round(sum(p for p, _ in rows), 2), "exit_reasons": exits}


if __name__ == "__main__":
    trials = json.load(open(sys.argv[1]))
    done = set()
    if os.path.exists(LOG):
        done = {json.loads(l)["id"] for l in open(LOG)}
    todo = [t for t in trials if t["id"] not in done]
    print("to run:", [t["id"] for t in todo], flush=True)
    with Pool(int(os.environ.get("WORKERS", "5"))) as pool, open(LOG, "a") as f:
        for row in pool.imap_unordered(run, todo):
            f.write(json.dumps(row) + "\n")
            f.flush()
            print(time.strftime("%H:%M:%S"), row["id"], "cagr", row["cagr"],
                  "dd", row["max_dd"], f"{row['secs']}s", flush=True)
    print("ALL DONE", flush=True)
