"""DIV1 report (declared 21 Dec 2026, honest_backtest_plan.md "DIV1"). From the repo root:

    py -3.14 research/div1_report.py

Writes research/div1_audit.csv (one row per credited dividend per holding per run)
and prints: the coverage report, the reproduction check, the AURUM validation, and
for each DIV1 run against its control the CAGR, worst-fall and year-by-year changes,
dividends received, and the effect on each major claim. No pass/fail.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

HERE = Path(__file__).parent
LOG = HERE / "trial_log.jsonl"
COVER = HERE.parent / "src/backend/app/data/backtest/nse_history/dividend_report.json"
PAIRS = [("DIV1-H2-X3", "HON-H2-X3"), ("DIV1-H2-EX", "HON-H2-EX"),
         ("DIV1-CAP1-10L-P1", "CAP1-10L-P1"), ("DIV1-CAP1-10L-P1-S50", "CAP1-10L-P1-S50"),
         ("DIV1-CAP2-10L-P1", "CAP2-10L-P1"), ("DIV1-CAP2-10L-P1-S50", "CAP2-10L-P1-S50"),
         ("DIV1-TAIL1-CTRL", "TAIL1-CTRL"), ("DIV1-TAIL1-LOCK", "TAIL1-LOCK"),
         ("DIV1-TAIL1-CTRL-S50", "TAIL1-CTRL-S50"), ("DIV1-TAIL1-LOCK-S50", "TAIL1-LOCK-S50"),
         ("DIV1-SIP-A-S1", "SIP-A-S1"), ("DIV1-H2-X3-AURUM", "HON-H2-X3"),
         ("DIV1-H2-X3-IMM", "DIV1-H2-X3")]


def load():
    runs = {}
    for line in LOG.read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        runs[d["id"]] = d                      # the last record of an id wins
    return runs


def yearly(run):
    eq, prev, out = run["year_end_equity"], run["settings"]["starting_capital"], {}
    for y in sorted(eq):
        out[y] = (eq[y] / prev - 1) * 100 if prev else None
        prev = eq[y]
    return out


def main():
    runs = load()
    if COVER.exists():
        print("Coverage (NSE dividend records):", json.loads(COVER.read_text()))
    off, ctl = runs.get("DIV1-H2-X3-OFF"), runs.get("HON-H2-X3")
    if off and ctl:
        same = (off["cagr"], off["max_dd"], off["year_end_equity"]) == \
               (ctl["cagr"], ctl["max_dd"], ctl["year_end_equity"])
        print(f"\nReproduction (dividends off): DIV1-H2-X3-OFF {off['cagr']} / {off['max_dd']} vs "
              f"HON-H2-X3 {ctl['cagr']} / {ctl['max_dd']}: {'IDENTICAL' if same else 'DIFFERENT'}")

    rows = []
    for rid, d in runs.items():
        for a in (d.get("dividends") or {}).get("audit", []):
            rows.append({"run": rid, **a})
    if rows:
        with open(HERE / "div1_audit.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"Audit: {len(rows)} credited dividend rows -> research/div1_audit.csv")

    tail = runs.get("DIV1-TAIL1-CTRL")
    if tail:
        ex = [e for e in tail["capacity"]["exit_log"] if e["symbol"] == "AURUM"
              and e["trigger_date"] == "2020-12-23"]
        dv = [a for a in tail["dividends"]["audit"] if a["symbol"] == "AURUM"
              and a["ex_date"] == "2020-12-23"]
        if ex and dv:
            e, a = ex[0], dv[0]
            before = a["qty"] * 985.65                   # value at the 22 Dec 2020 close
            print(f"\nAURUM validation (DIV1-TAIL1-CTRL): {a['qty']} shares; value at 22 Dec close "
                  f"Rs {before:,.0f}; stop proceeds Rs {e['proceeds']:,.0f}; dividend gross "
                  f"Rs {a['gross']:,.0f}, net Rs {a['net']:,.0f}")
            print(f"  proceeds + gross = {(e['proceeds'] + a['gross']) / before * 100 - 100:+.2f}% vs the "
                  f"pre-ex value; + net = {(e['proceeds'] + a['net']) / before * 100 - 100:+.2f}% "
                  f"(was {e['proceeds'] / before * 100 - 100:+.2f}% without the dividend)")

    print("\nPairs (DIV1 vs control): CAGR, worst fall, dividends")
    for new, old in PAIRS:
        a, b = runs.get(new), runs.get(old)
        if not (a and b):
            continue
        dv = a.get("dividends") or {}
        fe = a["year_end_equity"][max(a["year_end_equity"])]
        print(f"  {new:22} CAGR {b['cagr']:6.2f} -> {a['cagr']:6.2f} ({a['cagr'] - b['cagr']:+.2f})  "
              f"worst fall {b['max_dd']:7.2f} -> {a['max_dd']:7.2f} ({a['max_dd'] - b['max_dd']:+.2f})  "
              f"dividends {dv.get('credited', 0)} gross Rs {dv.get('gross', 0) / 1e5:,.1f} L net "
              f"Rs {dv.get('net', 0) / 1e5:,.1f} L (net received = {dv.get('net', 0) / fe * 100:.1f}% "
              f"of final equity)")
        if "contribution" in a:
            ca, cb = a["contribution"], b["contribution"]
            print(f"      SIP XIRR after exit tax {cb['xirr_after_exit_pct']} -> {ca['xirr_after_exit_pct']} "
                  f"(index SIP {ca['benchmark']['xirr_after_exit_pct']})")
        if "exit_log" in (a.get("capacity") or {}):
            print("      (TAIL1 exit-log hits are unchanged by DIV1: the hit excludes dividends)")
    print("\nYear-by-year return change, DIV1-H2-X3 vs HON-H2-X3 (points):")
    a, b = runs.get("DIV1-H2-X3"), runs.get("HON-H2-X3")
    if a and b:
        ya, yb = yearly(a), yearly(b)
        print("  " + "  ".join(f"{y}:{ya[y] - yb[y]:+.1f}" for y in sorted(ya) if y in yb))
        aur = runs.get("DIV1-H2-X3-AURUM")
        if aur:
            share = (aur["cagr"] - b["cagr"]) / (a["cagr"] - b["cagr"]) * 100 \
                if a["cagr"] != b["cagr"] else float("nan")
            print(f"  AURUM alone: CAGR {b['cagr']} -> {aur['cagr']} ({aur['cagr'] - b['cagr']:+.2f}); "
                  f"share of the full DIV1 change: {share:.0f}%")
    print("\nClaims:")
    x, e = runs.get("DIV1-H2-X3"), runs.get("DIV1-H2-EX")
    if x and e:
        print(f"  X3 vs exit-all: CAGR {x['cagr']} vs {e['cagr']} ({x['cagr'] - e['cagr']:+.2f}); "
              f"worst fall {x['max_dd']} vs {e['max_dd']}")
    for c in ("DIV1-CAP1-10L-P1", "DIV1-CAP1-10L-P1-S50", "DIV1-CAP2-10L-P1", "DIV1-CAP2-10L-P1-S50"):
        r = runs.get(c)
        if r:
            k = r["capacity"]
            print(f"  {c}: CAGR {r['cagr']} (TRI+3 = {r['bench_cagr'] + 3:.2f}); worst fall {r['max_dd']}; "
                  f"unfilled {k['unfilled_buy_pct']}%; max sell sessions {k['max_sell_sessions']}; "
                  f"open at end {k['still_selling_at_end']}"
                  + (f"; max unlocked sessions lock/thin {k['max_unlocked_sessions_lock']}/"
                     f"{k['max_unlocked_sessions_thin']}" if k.get("lock_proxy") else ""))
    for lock, ctrl in (("DIV1-TAIL1-LOCK", "DIV1-TAIL1-CTRL"), ("DIV1-TAIL1-LOCK-S50", "DIV1-TAIL1-CTRL-S50")):
        a, b = runs.get(lock), runs.get(ctrl)
        if a and b:
            print(f"  TAIL1 lock cost with dividends: {b['cagr']} -> {a['cagr']} ({a['cagr'] - b['cagr']:+.2f})")


if __name__ == "__main__":
    main()
