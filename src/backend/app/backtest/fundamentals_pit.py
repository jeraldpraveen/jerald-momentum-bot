"""Point-in-time quarterly fundamentals for research filters.

Source: data/backtest/fundamentals/quarters.csv, built by
research/build_fundamentals.py from NSE XBRL filings (mid-2018 onward).

A quarter is usable on a decision day only if it was announced strictly
BEFORE that day (`visible < as_of`), so a backtest never sees a number earlier
than a live trader could. Anything that cannot be computed from what was
public is None: research filters treat None as "unknown" and let the name
through (eliminate only on evidence).
"""

from __future__ import annotations

import bisect
import csv
import datetime as dt
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "backtest" / "fundamentals" / "quarters.csv"
STALE_DAYS = 200          # latest public quarter older than this -> no data
EQUITY_MAX_AGE = 400      # balance sheet only every 6 months; older than this -> no data
NUMERIC = ("revenue", "finance_costs", "pbt", "pat", "shares", "equity", "borrowings")


@dataclass(frozen=True)
class Quarter:
    q_end: dt.date
    visible: dt.date
    fin: bool
    revenue: float | None
    finance_costs: float | None
    pbt: float | None
    pat: float | None
    shares: float | None
    equity: float | None
    borrowings: float | None


def _f(v: str) -> float | None:
    return float(v) if v not in ("", None) else None


class FundamentalsPIT:
    def __init__(self, path: Path | str = DEFAULT_PATH):
        self.by_sym: dict[str, list[Quarter]] = {}
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                q = Quarter(q_end=dt.date.fromisoformat(r["q_end"]),
                            visible=dt.date.fromisoformat(r["visible"]),
                            fin=r["fin"] == "1", **{k: _f(r[k]) for k in NUMERIC})
                self.by_sym.setdefault(r["sym"], []).append(q)
        for qs in self.by_sym.values():
            qs.sort(key=lambda q: q.q_end)

    def public(self, sym: str, as_of: dt.date) -> list[Quarter]:
        """Quarters announced strictly before `as_of`, oldest first."""
        return [q for q in self.by_sym.get(sym, []) if q.visible < as_of]

    def metrics(self, sym: str, as_of: dt.date, price: float | None = None) -> dict | None:
        qs = self.public(sym, as_of)
        if not qs or (as_of - qs[-1].q_end).days > STALE_DAYS:
            return None
        last = qs[-1]
        ends = [q.q_end for q in qs]

        def at(target: dt.date) -> Quarter | None:     # the quarter ending near `target`
            i = bisect.bisect_left(ends, target - dt.timedelta(days=10))
            return qs[i] if i < len(qs) and abs((qs[i].q_end - target).days) <= 10 else None

        chain = [last]                                 # four consecutive quarters for TTM
        for _ in range(3):
            prev = at(chain[-1].q_end - dt.timedelta(days=91))
            if prev is None:
                break
            chain.append(prev)
        ttm = len(chain) == 4

        def tsum(field: str) -> float | None:
            vals = [getattr(q, field) for q in chain]
            return sum(vals) if ttm and all(v is not None for v in vals) else None

        ttm_pat, ttm_pbt, ttm_fin = tsum("pat"), tsum("pbt"), tsum("finance_costs")
        ly = at(last.q_end - dt.timedelta(days=365))

        def yoy(field: str) -> float | None:
            a, b = getattr(last, field), getattr(ly, field) if ly else None
            if a is None or b is None or b == 0:
                return None
            return (a - b) / abs(b)

        bs = next((q for q in reversed(qs) if q.equity is not None
                   and (as_of - q.q_end).days <= EQUITY_MAX_AGE), None)
        equity = bs.equity if bs else None

        out = {"q_end": last.q_end, "fin": last.fin, "ttm_pat": ttm_pat,
               "pat_yoy": yoy("pat"), "rev_yoy": yoy("revenue"),
               "coverage": None, "roe": None, "de": None, "pe": None}
        if not last.fin and ttm_pbt is not None and ttm_fin is not None:
            out["coverage"] = float("inf") if ttm_fin <= 0 else (ttm_pbt + ttm_fin) / ttm_fin
        if ttm_pat is not None and equity and equity > 0:
            out["roe"] = ttm_pat / equity
        if not last.fin and bs is not None and bs.borrowings is not None and equity and equity > 0:
            out["de"] = bs.borrowings / equity
        if price and last.shares and ttm_pat and ttm_pat > 0:
            out["pe"] = price * last.shares / ttm_pat
        return out


# filter key -> (metric, comparison). A None metric passes (unknown is not evidence).
FILTER_KEYS = {
    "min_coverage": ("coverage", ">="),
    "min_ttm_pat": ("ttm_pat", ">"),
    "min_pat_yoy": ("pat_yoy", ">"),
    "min_rev_yoy": ("rev_yoy", ">="),
    "min_roe": ("roe", ">="),
    "max_de": ("de", "<="),
    "max_pe": ("pe", "<="),
}


def passes(m: dict | None, rule: dict) -> tuple[bool, bool]:
    """(passes, known): every rule in `rule` must hold; unknown metrics pass."""
    if m is None:
        return True, False
    known = True
    for key, limit in rule.items():
        metric, op = FILTER_KEYS[key]
        v = m.get(metric)
        if v is None:
            known = False
            continue
        ok = v >= limit if op == ">=" else v > limit if op == ">" else v <= limit
        if not ok:
            return False, True
    return True, known
