"""Choose the shareholding XBRL files the pledge test needs.

For every (symbol, shortlist week) in research/pledge_target_weeks.csv, the
filing in force is the latest quarter whose NSE broadcast time is strictly
before that Friday (point in time). Only those filings are fetched.

Usage (from repo root):  py -3.14 research/build_pledge_items.py
Writes research/pledge_items.json: [{"key": "SYM|DD-MON-YYYY", "path": "/corporate/xbrl/..."}]
"""
import glob
import gzip
import json
import os
from datetime import datetime
from urllib.parse import urlparse

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "..", "src", "backend", "app", "data", "backtest", "shareholding", "raw")


def ts(s):
    for f in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y"):
        try:
            return datetime.strptime(str(s).strip().title(), f)
        except ValueError:
            pass
    return None


def main():
    master = {}
    empty = []
    for p in sorted(glob.glob(os.path.join(RAW, "nse_shpm_*.json.gz"))):
        d = json.load(gzip.open(p))
        master.update(d["symbols"])
        empty += d["empty"]
    weeks = pd.read_csv(os.path.join(HERE, "pledge_target_weeks.csv"))
    weeks["base"] = weeks["symbol"].str.split("_D").str[0]
    items, need, no_xml, no_filing, no_master = {}, 0, 0, 0, 0
    for r in weeks.itertuples():
        rows = master.get(r.base)
        if not rows:
            no_master += 1
            continue
        fri = datetime.fromisoformat(r.week)
        known = [(ts(x["broadcastDate"]) or ts(x["submissionDate"]), x) for x in rows]
        known = [(t, x) for t, x in known if t is not None and t < fri]
        if not known:
            no_filing += 1
            continue
        t, x = max(known, key=lambda k: k[0])
        need += 1
        if not str(x["xbrl"]).endswith(".xml"):
            no_xml += 1
            continue
        items[f'{r.base}|{x["date"]}'] = urlparse(x["xbrl"]).path
    out = [{"key": k, "path": v} for k, v in sorted(items.items())]
    json.dump(out, open(os.path.join(HERE, "pledge_items.json"), "w"))
    print({"symbol_weeks": len(weeks), "no_master": no_master, "no_filing_before": no_filing,
           "weeks_with_filing": need, "filing_without_xml": no_xml,
           "distinct_xml_files": len(out), "empty_symbols": len(empty)})


if __name__ == "__main__":
    main()
