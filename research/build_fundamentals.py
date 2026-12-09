"""Build the clean point-in-time quarterly fundamentals table.

Usage (from the repo root):
    py -3.14 research/build_fundamentals.py

Reads every collected NSE bundle in src/backend/app/data/backtest/fundamentals/raw/
(nse_*_b*.json.gz) and writes fundamentals/quarters.csv: one row per symbol and
quarter, with the date the numbers became PUBLIC.

Rules (fixed before any fundamentals test was run):
- One filing per symbol-quarter: the first-announced standalone filing
  (consolidated only when no standalone exists), as chosen at collection time.
- visible = the broadcast date. A result is usable only on a decision day
  strictly AFTER it (the engine enforces `visible < friday`). A filing with no
  broadcast date becomes visible 90 days after quarter end (later than 95% of
  real announcements, which arrive a median 38 days after quarter end).
- Only 3-month periods are kept (21,001 of 21,466 filings); 6-month filings
  are dropped rather than guessed into quarters.
- Values are in rupees as filed. shares = paid-up capital / face value, which
  follows splits and bonuses without needing EPS (EPS is not split-adjusted).
- Banks / NBFCs that file the banking format (InterestEarned) use interest
  earned as revenue and are flagged `fin=1`; coverage and leverage rules do
  not apply to them.
- Balance-sheet items (equity, borrowings, assets, cash) exist only in
  half-year and year-end filings; other rows leave them blank.
"""
import csv
import datetime as dt
import glob
import gzip
import json
import os

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                    "src", "backend", "app", "data", "backtest", "fundamentals")
RAW = os.path.join(ROOT, "raw")
OUT = os.path.join(ROOT, "quarters.csv")
NO_BCAST_LAG = 90

COLS = ["sym", "q_end", "visible", "visible_estimated", "std", "fin",
        "revenue", "other_income", "finance_costs", "depreciation", "pbt_pre_exc",
        "exceptional", "pbt", "tax", "pat", "paid_up", "face_value", "shares",
        "equity", "borrowings", "assets", "cash"]


def num(f, key, ctx="OneD"):
    v = f.get(f"{key}@{ctx}")
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def main():
    rows, seen, skipped = {}, 0, {"no_period": 0, "not_quarter": 0, "dupe": 0}
    for path in sorted(glob.glob(os.path.join(RAW, "nse_*_b*.json.gz"))):
        if "pilot" in os.path.basename(path):
            continue
        for x in json.load(gzip.open(path))["facts"]:
            seen += 1
            f = x["f"]
            s, e = f.get("DateOfStartOfReportingPeriod@OneD"), f.get("DateOfEndOfReportingPeriod@OneD")
            if not (s and e):
                skipped["no_period"] += 1
                continue
            start, end = dt.date.fromisoformat(s), dt.date.fromisoformat(e)
            if not 80 <= (end - start).days <= 100:
                skipped["not_quarter"] += 1
                continue
            if x.get("bcast"):
                visible = dt.datetime.strptime(x["bcast"][:11], "%d-%b-%Y").date()
                est = 0
            else:
                visible, est = end + dt.timedelta(days=NO_BCAST_LAG), 1
            fin = 1 if num(f, "InterestEarned") is not None else 0
            revenue = num(f, "RevenueFromOperations")
            if revenue is None and fin:
                revenue = num(f, "InterestEarned")
            paid_up, face = num(f, "PaidUpValueOfEquityShareCapital"), num(f, "FaceValueOfEquityShareCapital")
            shares = paid_up / face if paid_up and face else None
            bn, bc = num(f, "BorrowingsNoncurrent", "OneI"), num(f, "BorrowingsCurrent", "OneI")
            row = {
                "sym": x["sym"], "q_end": end.isoformat(), "visible": visible.isoformat(),
                "visible_estimated": est, "std": int(bool(x.get("std"))), "fin": fin,
                "revenue": revenue, "other_income": num(f, "OtherIncome"),
                "finance_costs": num(f, "FinanceCosts"),
                "depreciation": num(f, "DepreciationDepletionAndAmortisationExpense"),
                "pbt_pre_exc": num(f, "ProfitBeforeExceptionalItemsAndTax"),
                "exceptional": num(f, "ExceptionalItemsBeforeTax"),
                "pbt": num(f, "ProfitBeforeTax"), "tax": num(f, "TaxExpense"),
                "pat": num(f, "ProfitLossForPeriod"),
                "paid_up": paid_up, "face_value": face, "shares": shares,
                "equity": num(f, "Equity", "OneI"),
                "borrowings": (bn or 0) + (bc or 0) if (bn is not None or bc is not None) else None,
                "assets": num(f, "Assets", "OneI"), "cash": num(f, "CashAndCashEquivalents", "OneI"),
            }
            key = (row["sym"], row["q_end"])
            if key in rows:
                # The two NSE feeds spell the quarter-end differently, so one
                # quarter can arrive twice (and resumed batches overlap by a
                # filing). Same rule as collection: standalone first, then the
                # earliest announcement.
                skipped["dupe"] += 1
                old = rows[key]
                better = row["std"] > old["std"] or (
                    row["std"] == old["std"] and row["visible"] < old["visible"])
                if not better:
                    continue
            rows[key] = row
    out = sorted(rows.values(), key=lambda r: (r["sym"], r["q_end"]))
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        for r in out:
            w.writerow({k: ("" if r[k] is None else r[k]) for k in COLS})
    syms = {r["sym"] for r in out}
    print(f"filings read {seen}; quarters written {len(out)} for {len(syms)} symbols; skipped {skipped}")
    print(f"visible estimated (no broadcast date): {sum(r['visible_estimated'] for r in out)}")
    print(f"financial-format rows: {sum(r['fin'] for r in out)}; with balance sheet: "
          f"{sum(1 for r in out if r['equity'] is not None)}")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
