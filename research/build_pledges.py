"""Promoter pledging from NSE shareholding-pattern XBRL -> pledges.csv.

Usage (from repo root):  py -3.14 research/build_pledges.py
Inputs : shareholding/raw/nse_shpm_*.json.gz (master lists: symbol, quarter,
         broadcast time, XBRL path) and nse_shpx_*.json.gz (the XBRL files).
Output : shareholding/pledges.csv
         symbol, quarter, visible, promoter_shares, total_shares,
         pledged_promoter, pledge_pct_promoter, pledge_pct_total, source
         and shareholding/pledges_report.json.

Facts used (in-bse-shp taxonomy, the filing's own numbers; newer filings use
the same names with _ContextI contexts):
  NumberOfShares                     @ ShareholdingOfPromoterAndPromoterGroupI
  NumberOfShares                     @ ShareholdingPatternI   (all shares)
  PledgedOrEncumberedNumberOfShares  @ ShareholdingOfPromoterAndPromoterGroupI
  (newer: NumberOfSharesEncumbered = pledge + NDU + other encumbrance)
A filing with no promoter pledge fact counts as 0% only when it answers the
"any promoter shares pledged or encumbered?" question with No; otherwise the
pledge is unknown (and unknown passes, as in the live rule).
`visible` = the NSE broadcast time (point in time).
"""
import glob
import gzip
import json
import os
import re
from datetime import datetime
from urllib.parse import urlparse

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SH = os.path.join(HERE, "..", "src", "backend", "app", "data", "backtest", "shareholding")
RAW = os.path.join(SH, "raw")
# Two taxonomies: the original (to ~2024) and the newer one (contexts end in
# _ContextI, pledge / non-disposal undertaking / other encumbrance split, with
# NumberOfSharesEncumbered as their total).
PROM = ("ShareholdingOfPromoterAndPromoterGroupI", "ShareholdingOfPromoterAndPromoterGroup_ContextI")
TOT = ("ShareholdingPatternI", "ShareholdingPattern_ContextI")
PLEDGE_TAGS = ("PledgedOrEncumberedNumberOfShares", "NumberOfSharesEncumbered")


def fact(t: str, tags, ctxs) -> float | None:
    for tag in (tags if isinstance(tags, tuple) else (tags,)):
        for ctx in (ctxs if isinstance(ctxs, tuple) else (ctxs,)):
            vals = re.findall(rf'<in-bse-shp:{tag}\s[^>]*contextRef="{ctx}"[^>]*>([^<]*)<', t)
            nums = [float(v) for v in vals if re.fullmatch(r"-?\d+(\.\d+)?", v.strip())]
            if nums:
                return max(nums)
    return None


def flag(t: str) -> str | None:
    """'no' if every promoter pledge/encumbrance question is answered false/no,
    'yes' if any is true/yes, None if the filing has no such question."""
    vals = [v.strip().lower() for v in re.findall(
        r'<in-bse-shp:WhetherAnySharesHeldByPromotersAre(?:PledgeOrOtherwiseEncumbered|Encumbered\w*?)'
        r'(?:ForPromoterAndPromoterGroup)?\s[^>]*>([^<]*)<', t)]
    if not vals:
        return None
    return "yes" if any(v in ("true", "yes") for v in vals) else "no"


def ts(s):
    for f in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y"):
        try:
            return datetime.strptime(str(s).strip().title(), f)
        except ValueError:
            pass
    return None


def main():
    meta = {}                       # xbrl file name -> (symbol, quarter, visible)
    for p in sorted(glob.glob(os.path.join(RAW, "nse_shpm_*.json.gz"))):
        for sym, rows in json.load(gzip.open(p))["symbols"].items():
            for r in rows:
                if str(r.get("xbrl", "")).endswith(".xml"):
                    v = ts(r.get("broadcastDate")) or ts(r.get("submissionDate"))
                    meta[os.path.basename(urlparse(r["xbrl"]).path)] = (sym, r["date"], v)
    out, stats = [], {"files": 0, "no_meta": 0, "known": 0, "zero_by_flag": 0, "unknown": 0,
                      "pct_over_100": 0}
    for p in sorted(glob.glob(os.path.join(RAW, "nse_shpx_*.json.gz"))):
        if p.endswith("_test.json.gz"):
            continue
        for name, t in json.load(gzip.open(p))["files"].items():
            stats["files"] += 1
            if name not in meta:
                stats["no_meta"] += 1
                continue
            sym, q, vis = meta[name]
            prom = fact(t, "NumberOfShares", PROM)
            tot = fact(t, "NumberOfShares", TOT)
            pl = fact(t, PLEDGE_TAGS, PROM)
            src = "fact"
            if pl is None:
                if flag(t) == "no":
                    pl, src = 0.0, "flag_no"
                    stats["zero_by_flag"] += 1
                else:
                    src = "unknown"
            pp = (100 * pl / prom) if pl is not None and prom else (0.0 if pl == 0 else None)
            pt = (100 * pl / tot) if pl is not None and tot else None
            if pp is not None and pp > 100.5:
                stats["pct_over_100"] += 1
                pp = None                  # inconsistent filing -> unknown
            stats["known" if pp is not None else "unknown"] += 1
            out.append({"symbol": sym, "quarter": datetime.strptime(q.title(), "%d-%b-%Y").date(),
                        "visible": vis.isoformat(sep=" ") if vis else None,
                        "promoter_shares": prom, "total_shares": tot, "pledged_promoter": pl,
                        "pledge_pct_promoter": None if pp is None else round(pp, 3),
                        "pledge_pct_total": None if pt is None else round(pt, 3),
                        "source": src, "file": name})
    df = pd.DataFrame(out).sort_values(["symbol", "visible"])
    df.to_csv(os.path.join(SH, "pledges.csv"), index=False)
    k = df["pledge_pct_promoter"].dropna()
    stats.update({"rows": len(df), "symbols": int(df["symbol"].nunique()),
                  "over_20pct": int((k > 20).sum()), "over_10pct": int((k > 10).sum()),
                  "over_50pct": int((k > 50).sum()), "any_pledge": int((k > 0).sum())})
    json.dump(stats, open(os.path.join(SH, "pledges_report.json"), "w"), indent=1)
    print(stats)


if __name__ == "__main__":
    main()
