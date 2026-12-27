"""TAIL1 report (declared 20 Dec 2026): every measure in honest_backtest_plan.md
"TAIL1", from the per-exit log in trial_log.jsonl. Run from the repo root:

    py -3.14 research/tail1_report.py
"""
from __future__ import annotations

import datetime as dt
import json
from collections import defaultdict
from pathlib import Path

LOG = Path(__file__).with_name("trial_log.jsonl")
IDS = ["TAIL1-CTRL", "TAIL1-LOCK", "TAIL1-CTRL-S50", "TAIL1-LOCK-S50"]


def load():
    out = {}
    for line in LOG.read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        if d["id"] in IDS:
            out[d["id"]] = d
    return out


def pct(n, d):
    return f"{n} ({n / d * 100:.1f}%)" if d else "0"


def worst(rows, key):
    rows = [r for r in rows if r[key] is not None]
    if not rows:
        return "none"
    r = min(rows, key=lambda r: r[key])
    return f"{r[key]:.2f}% {r['symbol']} ({r['reason']}, {r['trigger_date']})"


def report(rid, run):
    log = run["capacity"]["exit_log"]
    done = [e for e in log if e["done"]]
    print(f"\n=== {rid}: CAGR {run['cagr']}  worst fall {run['max_dd']}  exits {len(log)} "
          f"(open at end {len(log) - len(done)}) ===")
    by = defaultdict(list)
    for e in log:
        by[e["reason"]].append(e)
    print("  exits by reason:", {k: len(v) for k, v in sorted(by.items())},
          "| regime_red (must be 0):", len(by.get("regime_red", [])))
    for label, rows in [("ALL", log)] + sorted(by.items()):
        n = len(rows)
        locked = [e for e in rows if e["proxy_sessions"]]
        print(f"  [{label}] n={n}")
        print(f"    (2) worst return from entry {worst(rows, 'return_from_entry_pct')}; worst after "
              f"trigger {worst(rows, 'loss_after_trigger_pct')}; worst portfolio hit "
              f"{worst(rows, 'portfolio_hit_pct')}")
        print(f"    (3) proxy on trigger day {pct(sum(e['proxy_on_trigger'] for e in rows), n)}; any proxy "
              f"{pct(len(locked), n)}; from entry < -20/-50/-80%: "
              + " / ".join(pct(sum(1 for e in rows if (e['return_from_entry_pct'] or 0) < -t), n)
                           for t in (20, 50, 80))
              + "; after trigger < -5/-20/-50%: "
              + " / ".join(pct(sum(1 for e in rows if (e['loss_after_trigger_pct'] or 0) < -t), n)
                           for t in (5, 20, 50)))
    locked = [e for e in log if e["proxy_sessions"]]
    print(f"  (4) lower-lock events per 100 exits: {len(locked) / len(log) * 100:.2f}"
          if log else "  (4) no exits")
    print("  (5) locked exits (trigger, symbol, reason, proxy sessions, after trigger %, hit %):")
    for e in sorted(locked, key=lambda e: e["trigger_date"]):
        print(f"      {e['trigger_date']} {e['symbol']:12} {e['reason']:10} {e['proxy_sessions']:3} "
              f"{e['loss_after_trigger_pct']:8.2f} {e['portfolio_hit_pct']:8.3f}"
              + ("" if e["done"] else "  OPEN AT END")
              + ("  delisted while selling" if e["delisted_while_selling"] else ""))
    yearly = defaultdict(float)
    for e in locked:
        yearly[e["trigger_date"][:4]] += e["portfolio_hit_pct"]
    print("      yearly sum of locked hits %:", {y: round(v, 3) for y, v in sorted(yearly.items())})
    days = sorted(locked, key=lambda e: e["trigger_date"])
    w52 = 0.0
    for e in days:
        t0 = dt.date.fromisoformat(e["trigger_date"])
        s = sum(x["portfolio_hit_pct"] for x in days
                if t0 <= dt.date.fromisoformat(x["trigger_date"]) < t0 + dt.timedelta(days=364))
        w52 = min(w52, s)
    print(f"      worst single locked hit: {worst(locked, 'portfolio_hit_pct')}; "
          f"worst 52-week sum: {w52:.3f}%")
    spans = [(dt.date.fromisoformat(e["trigger_date"]), dt.date.fromisoformat(e["exit_date"]))
             for e in locked]
    most, at = 0, None
    for a, _ in spans:
        n = sum(1 for x, y in spans if x <= a <= y)
        if n > most:
            most, at = n, a
    weeks = defaultdict(float)
    weeks_all = defaultdict(float)
    for e in log:
        k = dt.date.fromisoformat(e["trigger_date"]).isocalendar()[:2]
        weeks_all[k] += e["portfolio_hit_pct"] or 0
        if e["proxy_sessions"]:
            weeks[k] += e["portfolio_hit_pct"]
    wl = min(weeks.items(), key=lambda kv: kv[1]) if weeks else None
    wa = min(weeks_all.items(), key=lambda kv: kv[1]) if weeks_all else None
    print(f"  (6) most positions waiting on a proxy at once: {most}" + (f" (from {at})" if at else "")
          + f"; worst week, locked exits: {wl[1]:.3f}% (ISO week {wl[0]})" if wl else "")
    if wa:
        print(f"      worst week, all exits: {wa[1]:.3f}% (ISO week {wa[0]})")


def main():
    runs = load()
    for rid in IDS:
        if rid in runs:
            report(rid, runs[rid])
    print("\n(7) LOCK - CTRL:")
    for lock, ctrl in (("TAIL1-LOCK", "TAIL1-CTRL"), ("TAIL1-LOCK-S50", "TAIL1-CTRL-S50")):
        if lock in runs and ctrl in runs:
            a, b = runs[lock], runs[ctrl]
            print(f"  {lock}: CAGR {a['cagr']} vs {b['cagr']} ({a['cagr'] - b['cagr']:+.2f}); worst fall "
                  f"{a['max_dd']} vs {b['max_dd']} ({a['max_dd'] - b['max_dd']:+.2f})")


if __name__ == "__main__":
    main()
