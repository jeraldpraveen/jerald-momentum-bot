"""Survivorship-free backtest data from NSE daily bhavcopies (2006-2026).

Usage (from src/backend):
    py -3.14 -I ../../research/build_nse_universe.py [--parse-only]

Inputs  (data/backtest/nse_history/raw/):
    nse_bhav_YYYY-MM.json.gz   one month of daily bhavcopy CSV text per file
    nse_ca_all.json.gz         NSE corporate actions 2006-2026 (validation only)
Outputs (data/backtest/):
    nse_history/daily.parquet          every EQ/BE/BZ row, one per symbol-day
    prices_nse/<SYM>.NS.parquet        split/bonus-adjusted OHLCV per entity
    universes/nse_dyn.csv              every entity ever in the universe
    universes/nse_dyn.membership.csv   effective_from, symbol, rank, sleeve
    nse_history/structural_events.csv  schemes/demergers/rights by entity (P2 test)
    nse_history/build_report.json      counts and validation numbers

Method (declared 10 Dec 2026, before any backtest on this data):
  * Rows: series EQ, BE, BZ only (no SME, ETFs, bonds). ETFs and funds are
    dropped by ISIN prefix INF where an ISIN exists, else by name pattern.
  * Adjustment: split/bonus ratios from NSE corporate-action records, each
    applied only if the ex-date open gap confirms it (within 25%). An
    unexplained open gap over 35% DOWN that sits near a split/bonus
    ratio (1/2, 2/3, 1/5 ...) within 5%, on a stock above Rs 2, with the
    close and the close 5 sessions later confirming the new level, is
    treated as an unrecorded action (mostly demergers); every other
    big gap is left as a real price move and counted in the report.
    Dividends are NOT adjusted (price return, not total return) — this makes
    the honest backtest slightly conservative versus the yfinance data.
  * Renames: symbol A that stops trading on day d is linked to symbol B that
    starts on the next session when B's first PREVCLOSE equals A's last close
    (within 0.5%) and, where both have ISINs, the issuer code matches.
  * Symbol reuse: a symbol that vanishes for over 60 sessions and comes back
    with an unrelated PREVCLOSE is a different company; the older one gets the
    suffix _D<yyyymm of its last day>.
  * Universe: reconstituted twice a year like NSE indices. Cut-off = last
    session of January / July; rank by the median daily traded value over the
    trailing 6 months (a session the stock did not trade counts as zero);
    effective from 1 March / 1 September. Ranks 101-500 = MIDSMALLCAP400
    sleeve, 501-750 = MICROCAP250 sleeve. Needs >= 20 sessions listed.
  * Sector: today's NSE sector for names in the current universe files; a
    name with no known sector gets its own bucket (UNK-<sym>), so the
    3-per-sector cap never binds on it (sensitivity: one shared bucket).
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import gzip
import io
import json
import os
import re
import sys
from collections import defaultdict

import numpy as np
import pandas as pd

BT = os.path.join("app", "data", "backtest")
RAW = os.path.join(BT, "nse_history", "raw")
DAILY = os.path.join(BT, "nse_history", "daily.parquet")
REPORT = os.path.join(BT, "nse_history", "build_report.json")
PRICES = os.path.join(BT, "prices_nse")
DIVIDENDS = os.path.join(BT, "nse_history", "dividend_events.csv")
DIV_REPORT = os.path.join(BT, "nse_history", "dividend_report.json")
UNIV = os.path.join(BT, "universes")
UID = "nse_dyn"

SERIES = {"EQ", "BE", "BZ"}
ADJ_TOL, ADJ_ABS = 0.005, 0.10
REUSE_GAP = 60
RANK_LO, RANK_MICRO, RANK_HI = 101, 501, 750
SLEEVE_MAIN = "MIDSMALLCAP400"
ETF_NAME = re.compile(r"BEES$|ETF|^NIFTY|^SETF|^LIQUID|^GOLD(SHARE|IETF)|^BSLGOLD|^ICICIB22"
                      r"|^KOTAK(GOLD|NIFTY|BANK|PSU)|^HDFCMF|^QGOLD|^IDBIGOLD|^AXISGOLD|^CPSE"
                      r"|^MON100|^MAFANG|^N100|^JUNIORBEES|^INFRABEES|^SBIETF|^UTI(NIFTY|SENSEX)")

OLD_COLS = {"SYMBOL": "symbol", "SERIES": "series", "OPEN": "open", "HIGH": "high",
            "LOW": "low", "CLOSE": "close", "PREVCLOSE": "prevclose",
            "TOTTRDQTY": "volume", "TOTTRDVAL": "value", "ISIN": "isin"}
NEW_COLS = {"TckrSymb": "symbol", "SctySrs": "series", "OpnPric": "open", "HghPric": "high",
            "LwPric": "low", "ClsPric": "close", "PrvsClsgPric": "prevclose",
            "TtlTradgVol": "volume", "TtlTrfVal": "value", "ISIN": "isin"}


# ---------------------------------------------------------------- parsing
def parse_day(day: str, text: str) -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(text), dtype=str)
    df.columns = [c.strip() for c in df.columns]
    cols = NEW_COLS if "TckrSymb" in df.columns else OLD_COLS
    df = df[[c for c in cols if c in df.columns]].rename(columns=cols)
    if "isin" not in df:
        df["isin"] = ""
    for c in ("symbol", "series", "isin"):
        df[c] = df[c].fillna("").str.strip()
    df = df[df["series"].isin(SERIES)].copy()
    for c in ("open", "high", "low", "close", "prevclose", "volume", "value"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["date"] = pd.Timestamp(day)
    return df


def parse_all() -> tuple[pd.DataFrame, dict]:
    files = sorted(glob.glob(os.path.join(RAW, "nse_bhav_*.json.gz")))
    frames, months, missing, bad = [], [], 0, []
    for f in files:
        blob = json.load(gzip.open(f))
        months.append(blob["month"])
        missing += len(blob.get("missing") or [])
        if blob.get("error"):
            bad.append((blob["month"], blob["error"]))
        for day, text in sorted(blob["days"].items()):
            if text and text.strip():
                frames.append(parse_day(day, text))
    df = pd.concat(frames, ignore_index=True)
    # One row per symbol-day: a name switching EQ->BE keeps the busier row,
    # and the day's traded value is the sum over its series.
    df = df.sort_values(["symbol", "date", "value"], ascending=[True, True, False])
    tot = df.groupby(["symbol", "date"])["value"].transform("sum")
    df["value"] = tot
    df = df.drop_duplicates(["symbol", "date"], keep="first").reset_index(drop=True)
    df = df.dropna(subset=["open", "high", "low", "close"])
    df = df[df["close"] > 0]
    info = {"files": len(files), "first_month": months[0], "last_month": months[-1],
            "sessions": int(df["date"].nunique()), "rows": int(len(df)),
            "symbols": int(df["symbol"].nunique()), "missing_days_logged": missing,
            "months_with_error": bad}
    return df, info


# ---------------------------------------------------------------- entities
def issuer(isin: str) -> str:
    return isin[:7] if isinstance(isin, str) and isin.startswith("INE") else ""


def build_entities(df: pd.DataFrame) -> tuple[dict[str, pd.DataFrame], dict]:
    """Split symbols on reuse, link renames; return {entity_name: frame}."""
    sessions = np.sort(df["date"].unique())
    pos = {d: i for i, d in enumerate(sessions)}
    df["si"] = df["date"].map(pos)

    # 1. segments: break a symbol where it vanished > REUSE_GAP sessions and
    #    came back with an unrelated prevclose.
    segs = []          # (symbol, frame)
    reused = 0
    for sym, g in df.groupby("symbol", sort=False):
        g = g.sort_values("si")
        si = g["si"].to_numpy()
        gap = np.diff(si)
        pc = g["prevclose"].to_numpy()
        cl = g["close"].to_numpy()
        cut = [0]
        for k in np.nonzero(gap > REUSE_GAP)[0]:
            if not (abs(pc[k + 1] / cl[k] - 1) <= ADJ_TOL):
                cut.append(k + 1)
        cut.append(len(g))
        reused += len(cut) - 2
        for a, b in zip(cut[:-1], cut[1:]):
            segs.append((sym, g.iloc[a:b]))

    # 2. renames: segment ending at session s links to one starting at s+1
    starts = defaultdict(list)
    for idx, (sym, g) in enumerate(segs):
        starts[int(g["si"].iloc[0])].append(idx)
    nxt: dict[int, int] = {}
    prv: dict[int, int] = {}
    last_si = len(sessions) - 1
    for idx, (sym, g) in enumerate(segs):
        end = int(g["si"].iloc[-1])
        if end >= last_si:
            continue
        lc = float(g["close"].iloc[-1])
        iss = issuer(next((x for x in g["isin"][::-1] if x), ""))
        cands = []
        for j in starts.get(end + 1, []) + starts.get(end + 2, []):
            if j == idx or j in prv or segs[j][0] == sym:
                continue
            h = segs[j][1]
            p0 = float(h["prevclose"].iloc[0])
            if not (p0 > 0 and abs(p0 / lc - 1) <= ADJ_TOL):
                continue
            iss2 = issuer(next((x for x in h["isin"] if x), ""))
            if iss and iss2 and iss != iss2:
                continue
            cands.append(j)
        if len(cands) == 1:
            nxt[idx], prv[cands[0]] = cands[0], idx

    # 3. chains -> entities named after their latest symbol
    entities: dict[str, pd.DataFrame] = {}
    renames = []
    for idx in range(len(segs)):
        if idx in prv:
            continue
        chain = [idx]
        while chain[-1] in nxt:
            chain.append(nxt[chain[-1]])
        frame = pd.concat([segs[k][1] for k in chain]).sort_values("si")
        name = segs[chain[-1]][0]
        if int(frame["si"].iloc[-1]) < last_si - REUSE_GAP:
            # dead entity: if its symbol lives on (reused), mark it
            pass
        if len(chain) > 1:
            renames.append([segs[k][0] for k in chain])
        key = name
        if key in entities:
            # an older segment of a reused symbol; suffix the OLDER one
            old, new = (entities[key], frame) if entities[key]["si"].iloc[-1] < frame["si"].iloc[-1] \
                else (frame, entities[key])
            tag = f"{key}_D{pd.Timestamp(sessions[int(old['si'].iloc[-1])]).strftime('%Y%m')}"
            entities[tag] = old
            entities[key] = new
        else:
            entities[key] = frame
    return entities, {"segments": len(segs), "reused_symbol_splits": reused,
                      "renames_linked": len(renames), "rename_examples": renames[:25],
                      "entities": len(entities), "sessions": sessions}


def is_fund(name: str, frame: pd.DataFrame) -> bool:
    isins = [x for x in frame["isin"] if x]
    if isins:
        return isins[-1].startswith("INF")
    return bool(ETF_NAME.search(name.split("_D")[0]))


# ---------------------------------------------------------------- adjustment
# NSE's PREVCLOSE in the old bhavcopy is NOT adjusted on an ex-date (Siemens,
# 13 Jun 2006: prevclose 4104 after a 10->2 split). Ratios therefore come from
# NSE's corporate-action records, each confirmed against the actual price gap.
NICE = sorted({round(b / (a + b), 6) for a in range(1, 6) for b in range(1, 6)}
              | {round(t / f, 6) for f in (2, 5, 10) for t in (1, 2, 5) if t < f}
              | {0.1, 0.2, 0.25, 0.5, 1 / 3})
GAP_BIG = 0.35          # an unexplained open gap this large is examined
NICE_TOL = 0.05
CONFIRM_TOL = 0.25
MIN_PX = 2.0            # below Rs 2 a one-tick move can look like a ratio


def ca_factor(subject: str) -> float | None:
    s = subject.lower()
    f = 1.0
    found = False
    m = re.search(r"\bbon(?:us)?\s*(?!deb)[-:]?\s*(\d+)\s*:\s*(\d+)", s)
    if m and int(m.group(1)) > 0:
        a, b = int(m.group(1)), int(m.group(2))
        f *= b / (a + b)
        found = True
    m = re.search(r"split|sub-?div|consolidat|\bspl\b(?![\s.-]*div)", s)
    if m:
        nums = re.findall(r"(\d+(?:\.\d+)?)", s[m.start():])
        if len(nums) >= 2 and float(nums[0]) > 0 and float(nums[1]) > 0 \
                and float(nums[0]) != float(nums[1]):
            f *= float(nums[1]) / float(nums[0])
            found = True
    return f if found else None


def load_ca() -> dict[str, list[tuple[pd.Timestamp, float, str]]]:
    p = os.path.join(RAW, "nse_ca_all.json.gz")
    out: dict[str, list] = defaultdict(list)
    if not os.path.exists(p):
        return out
    for r in json.load(gzip.open(p))["rows"]:
        if r.get("series") not in (None, "", "EQ", "BE", "BZ"):
            continue
        f = ca_factor(str(r.get("subject", "")))
        if f is None:
            continue
        try:
            exd = pd.Timestamp(dt.datetime.strptime(r.get("exDate", ""), "%d-%b-%Y"))
        except ValueError:
            continue
        out[str(r.get("symbol", "")).upper()].append((exd, f, r.get("subject", "")))
    # A split and a bonus on the same ex-date are two records, but one price
    # gap: merge them (identical duplicate records count once).
    merged: dict[str, list] = {}
    for sym, recs in out.items():
        by: dict = defaultdict(dict)
        for exd, f, subj in recs:
            by[exd][subj.strip().lower()] = f
        merged[sym] = [(exd, float(np.prod(list(fs.values()))), " + ".join(fs))
                       for exd, fs in sorted(by.items())]
    return merged


def adjust(frame: pd.DataFrame, ca: dict, stats: dict, name: str = "") -> tuple[pd.DataFrame, list]:
    dates = frame["date"].to_numpy()
    op = frame["open"].to_numpy(dtype=float)
    cl = frame["close"].to_numpy(dtype=float)
    sy = frame["symbol"].to_numpy()
    gap = np.ones(len(cl))
    gap[1:] = op[1:] / cl[:-1]
    f = np.ones(len(cl))
    used = set()
    events = []
    # NSE lists an action under the symbol of its record date, which may be the
    # entity's later (renamed) symbol: try every symbol the entity carried.
    for sym in dict.fromkeys([*sy, name.split("_D")[0]]):
        for exd, fac, subj in ca.get(sym, []):
            stats["ca_records"] += 1
            k = int(np.searchsorted(dates, np.datetime64(exd)))
            best = None
            for j in (k, k + 1, k + 2, k - 1):
                if 1 <= j < len(cl) and j not in used \
                        and abs(gap[j] / fac - 1) <= CONFIRM_TOL:
                    best = j
                    break
            if best is None:
                stats["ca_unconfirmed"] += 1
                if len(stats["ca_unconfirmed_examples"]) < 25:
                    stats["ca_unconfirmed_examples"].append(
                        [sym, str(exd.date()), round(fac, 4), subj[:50]])
                continue
            stats["ca_confirmed"] += 1
            f[best] *= fac
            used.add(best)
            events.append((pd.Timestamp(dates[best]), round(fac, 4), "ca"))
    for j in np.nonzero(np.abs(gap - 1) > GAP_BIG)[0]:
        if j == 0 or j in used or cl[j - 1] < MIN_PX:
            continue                  # penny-stock ticks are not corporate actions
        near = min(NICE, key=lambda r: abs(gap[j] / r - 1))
        cc = cl[j] / cl[j - 1]
        c5 = cl[min(j + 5, len(cl) - 1)] / cl[j - 1]
        if gap[j] < 1 and abs(gap[j] / near - 1) <= NICE_TOL \
                and abs(cc / near - 1) <= CONFIRM_TOL and abs(c5 / near - 1) <= 0.35:
            f[j] *= near
            used.add(j)
            stats["nice_gap_adjusted"] += 1
            events.append((pd.Timestamp(dates[j]), round(near, 4), "gap"))
        else:
            stats["big_gap_left"] += 1
            if len(stats["big_gap_examples"]) < 40:
                stats["big_gap_examples"].append(
                    [str(sy[j]), str(pd.Timestamp(dates[j]).date()), round(float(gap[j]), 3)])
    cum = np.cumprod(f[::-1])[::-1]          # product of f[i..end]
    back = np.append(cum[1:], 1.0)           # product of f[i+1..end]
    out = pd.DataFrame({
        "open": op * back, "high": frame["high"].to_numpy() * back,
        "low": frame["low"].to_numpy() * back, "close": cl * back,
        "volume": frame["volume"].to_numpy() / back,
    }, index=pd.DatetimeIndex(dates, name="date"))
    return out, events


# ---------------------------------------------------------------- structural events
# Veto check 6 (Strategy.md 2.9.6) rules 1 and 4, as far as NSE's structured
# corporate-action list can express them: schemes / mergers / demergers /
# capital reductions / delistings (rule 1) and rights issues (rule 4).
STRUCT = [("scheme", r"scheme|arrangement|amalgam|merger|demerg|capital reduction"
                     r"|reduction of capital|delist"),
          ("rights", r"\bright")]


def structural_events(entities: dict) -> pd.DataFrame:
    p = os.path.join(RAW, "nse_ca_all.json.gz")
    if not os.path.exists(p):
        return pd.DataFrame(columns=["symbol", "ex_date", "kind", "subject"])
    spans = defaultdict(list)            # traded symbol -> [(first, last, entity)]
    for n, g in entities.items():
        for sym, h in g.groupby("symbol"):
            spans[sym].append((h["date"].iloc[0], h["date"].iloc[-1], n))
        spans[n.split("_D")[0]].append((g["date"].iloc[0], g["date"].iloc[-1], n))
    rows = []
    for r in json.load(gzip.open(p))["rows"]:
        subj = str(r.get("subject", ""))
        kind = next((k for k, pat in STRUCT if re.search(pat, subj.lower())), None)
        if kind is None:
            continue
        try:
            exd = pd.Timestamp(dt.datetime.strptime(r.get("exDate", ""), "%d-%b-%Y"))
        except ValueError:
            continue
        cands = spans.get(str(r.get("symbol", "")).upper(), [])
        # the entity trading under that symbol around the ex-date
        best = min(cands, key=lambda c: 0 if c[0] <= exd <= c[1] + pd.Timedelta(days=60)
                   else min(abs((exd - c[0]).days), abs((exd - c[1]).days)), default=None)
        if best is not None:
            rows.append({"symbol": best[2], "ex_date": exd.date().isoformat(),
                         "kind": kind, "subject": subj.strip()[:80]})
    return pd.DataFrame(rows).drop_duplicates(["symbol", "ex_date", "kind"])


# ---------------------------------------------------------------- dividends (DIV1)
# DIV1 (declared and approved 21 Dec 2026, honest_backtest_plan.md): cash
# dividends from NSE's corporate actions, mapped to price-store entities exactly
# as structural_events maps rights/demergers, with a status per record.
DIV_EXCLUDE = re.compile(r"right|premium|buy ?back|bonus|face value|split|debenture", re.I)
DIV_AMT = re.compile(r"(?:\brs|\bre|\binr)\s*\.?\s*[-:]?\s*(\d+(?:\.\d+)?)", re.I)


def dividend_amount(subject: str) -> tuple[float | None, str]:
    """Rupees per share from the dividend clauses of one NSE record subject.
    Returns (amount, "") or (None, reason)."""
    total, found = 0.0, False
    for seg in re.split(r"[/;]", subject):
        if "dividend" not in seg.lower():
            continue
        if DIV_EXCLUDE.search(seg):
            return None, "ambiguous: dividend text shares a clause with another action"
        parts = re.split(r"dividend", seg, flags=re.I)[1:]   # text after each "dividend"
        for part in parts:
            amts = DIV_AMT.findall(part)
            if len(amts) > 1:
                return None, "ambiguous: several amounts after one dividend word"
            if amts:
                total += float(amts[0])
                found = True
    if not found:
        return None, "no rupee amount"
    if total <= 0:
        return None, "zero amount"
    return total, ""


def dividend_events(entities: dict, sessions: np.ndarray) -> tuple[pd.DataFrame, dict]:
    p = os.path.join(RAW, "nse_ca_all.json.gz")
    spans = defaultdict(list)            # traded symbol -> [(entity, its dates under it)]
    for n, g in entities.items():
        for sym, h in g.groupby("symbol"):
            spans[sym].append((n, h["date"].to_numpy()))
        spans[n.split("_D")[0]].append((n, g["date"].to_numpy()))
    sess = np.asarray(sessions, dtype="datetime64[ns]")
    rows, counts = [], defaultdict(int)
    seen = set()
    for r in json.load(gzip.open(p))["rows"]:
        if r.get("series") not in (None, "", "EQ", "BE", "BZ"):
            continue
        subj = str(r.get("subject", ""))
        if "dividend" not in subj.lower():
            continue
        counts["dividend_records"] += 1
        base = {"nse_symbol": str(r.get("symbol", "")).upper(), "ex_date": r.get("exDate", ""),
                "record_date": r.get("recDate", ""), "subject": subj.strip()[:90]}
        amt, why = dividend_amount(subj)
        try:
            exd = pd.Timestamp(dt.datetime.strptime(r.get("exDate", ""), "%d-%b-%Y"))
        except ValueError:
            amt, why = None, "bad ex-date"
        if amt is None:
            counts["invalid"] += 1
            rows.append({**base, "status": "invalid", "reason": why})
            continue
        # the entity trading under that symbol within 5 sessions of the ex-date
        k = int(np.searchsorted(sess, np.datetime64(exd)))
        lo, hi = sess[max(0, k - 5)], sess[min(len(sess) - 1, k + 5)]
        cands = [n for n, d in spans.get(base["nse_symbol"], []) if ((d >= lo) & (d <= hi)).any()]
        cands = list(dict.fromkeys(cands))
        if len(cands) != 1:
            counts["unmatched"] += 1
            rows.append({**base, "amount": amt, "status": "unmatched",
                         "reason": "no entity trading under the symbol" if not cands
                         else f"several entities: {cands[:3]}"})
            continue
        ent = cands[0]
        key = (ent, exd, round(amt, 4))
        if key in seen:
            counts["duplicate"] += 1
            rows.append({**base, "entity": ent, "amount": amt, "status": "duplicate", "reason": ""})
            continue
        seen.add(key)
        g = entities[ent]
        before, on = g[g["date"] < exd], g[g["date"] >= exd]
        price_path = os.path.join(PRICES, f"{ent}.NS.parquet")
        if before.empty or on.empty or not os.path.exists(price_path):
            counts["unmatched"] += 1
            rows.append({**base, "entity": ent, "amount": amt, "status": "unmatched",
                         "reason": "no bar before/after the ex-date, or not in the price store"})
            continue
        raw_pc = float(before["close"].iloc[-1])
        raw_op = float(on["open"].iloc[0])
        adj = pd.read_parquet(price_path)
        d0 = before["date"].iloc[-1]
        factor = float(adj.loc[d0, "close"]) / raw_pc if d0 in adj.index and raw_pc > 0 else None
        pct = amt / raw_pc * 100 if raw_pc > 0 else None
        gap = raw_pc - raw_op
        row = {**base, "entity": ent, "ex_date": exd.date().isoformat(), "amount": amt,
               "factor": factor, "per_adj_share": amt * factor if factor else None,
               "raw_prev_close": raw_pc, "raw_ex_open": raw_op, "pct_of_close": pct,
               "gap_vs_amount": gap / amt if amt else None, "status": "credited", "reason": ""}
        if factor is None:
            row.update(status="unmatched", reason="no adjusted bar on the session before")
            counts["unmatched"] += 1
        elif pct is not None and pct >= 30 and gap < 0.5 * amt:
            row.update(status="rejected_exceptional", reason="≥30% of close but the ex-date gap is under half the amount")
            counts["rejected_exceptional"] += 1
        else:
            counts["credited"] += 1
        if pct is not None and pct >= 10:
            counts["exceptional_10"] += 1
        if pct is not None and pct >= 30:
            counts["exceptional_30"] += 1
        rows.append(row)
    return pd.DataFrame(rows), dict(counts)


# ---------------------------------------------------------------- universe
def membership(entities: dict, sessions: np.ndarray, funds: set) -> pd.DataFrame:
    names = sorted(n for n in entities if n not in funds)
    col = {n: k for k, n in enumerate(names)}
    val = np.zeros((len(sessions), len(names)), dtype=np.float64)
    listed = np.full(len(names), -1)
    alive = np.full(len(names), -1)
    for n in names:
        g = entities[n]
        k = col[n]
        si = g["si"].to_numpy()
        val[si, k] = g["value"].to_numpy(dtype=float)
        listed[k] = si[0]
        alive[k] = si[-1]
    rows = []
    sess = pd.DatetimeIndex(sessions)
    for year in range(sess[0].year, sess[-1].year + 1):
        for cut_m, eff_m in ((1, 3), (7, 9)):
            in_m = np.nonzero((sess.year == year) & (sess.month == cut_m))[0]
            if not len(in_m):
                continue
            c = in_m[-1]
            lo = np.searchsorted(sessions, np.datetime64(sess[c] - pd.DateOffset(months=6)), "right")
            if sess[lo] > sess[0] + pd.Timedelta(days=150) or lo == 0:
                pass
            if (sess[c] - sess[0]).days < 170:
                continue                     # not 6 months of history yet
            ok = (listed <= c - 20) & (alive >= c)       # listed a month, trading at cut
            win = val[lo:c + 1]
            # median over the window, counting days before listing as absent
            med = np.zeros(len(names))
            for k in np.nonzero(ok)[0]:
                start = max(lo, listed[k])
                med[k] = np.median(val[start:c + 1, k])
            order = [k for k in np.argsort(-med) if ok[k] and med[k] > 0]
            eff = dt.date(year, eff_m, 1)
            for r, k in enumerate(order, start=1):
                if RANK_LO <= r <= RANK_HI:
                    rows.append({"effective_from": eff.isoformat(), "symbol": names[k],
                                 "rank": r, "cutoff": sess[c].date().isoformat(),
                                 "median_value_cr": round(med[k] / 1e7, 3),
                                 "sleeve": ("MICROCAP250" if r >= RANK_MICRO
                                            else SLEEVE_MAIN)})
            del win
    return pd.DataFrame(rows)


def known_sectors() -> dict[str, str]:
    out = {}
    for p in sorted(glob.glob(os.path.join(UNIV, "*.csv"))):
        if os.path.basename(p).startswith(UID):
            continue
        u = pd.read_csv(p)
        if {"symbol", "sector"} <= set(u.columns):
            for s, sec in zip(u["symbol"], u["sector"]):
                if isinstance(s, str) and isinstance(sec, str) and sec.strip():
                    out.setdefault(s.strip().upper(), sec.strip())
    return out


# ---------------------------------------------------------------- validation
def compare_yf(adj: dict[str, pd.DataFrame], k: int = 400) -> dict:
    """For survivors: share of days where NSE-adjusted and yfinance daily
    returns differ by > 2% (a missed or wrong adjustment shows up here)."""
    yf_dir = os.path.join(BT, "prices")
    tot = bad = names = 0
    worst = []
    for n in sorted(adj)[:]:
        p = os.path.join(yf_dir, f"{n}.NS.parquet")
        if not os.path.exists(p):
            continue
        y = pd.read_parquet(p)["close"]
        y.index = pd.DatetimeIndex(y.index).tz_localize(None).normalize()
        a = adj[n]["close"]
        j = pd.concat([a.pct_change(), y.pct_change()], axis=1, join="inner").dropna()
        if len(j) < 50:
            continue
        d = (j.iloc[:, 0] - j.iloc[:, 1]).abs() > 0.02
        names += 1
        tot += len(j)
        bad += int(d.sum())
        worst.append((n, int(d.sum()), len(j)))
        if names >= k:
            break
    worst.sort(key=lambda x: -x[1])
    return {"names": names, "days": tot, "days_diff_gt_2pct": bad,
            "pct": round(100 * bad / tot, 3) if tot else None, "worst": worst[:20]}


# ---------------------------------------------------------------- main
def main() -> None:
    global RANK_LO, RANK_HI, RANK_MICRO, SLEEVE_MAIN
    ap = argparse.ArgumentParser()
    ap.add_argument("--parse-only", action="store_true")
    ap.add_argument("--reuse-daily", action="store_true")
    ap.add_argument("--dividends", action="store_true",
                    help="DIV1: write nse_history/dividend_events.csv only (needs the built price store)")
    # Extra universes (e.g. a large-cap one) from the same data. They never
    # delete or rewrite existing price files, so nse_dyn stays byte-identical.
    ap.add_argument("--uid", default=UID)
    ap.add_argument("--rank-lo", type=int, default=RANK_LO)
    ap.add_argument("--rank-hi", type=int, default=RANK_HI)
    ap.add_argument("--rank-micro", type=int, default=RANK_MICRO)
    ap.add_argument("--sleeve", default=SLEEVE_MAIN)
    a = ap.parse_args()
    RANK_LO, RANK_HI, RANK_MICRO, SLEEVE_MAIN = a.rank_lo, a.rank_hi, a.rank_micro, a.sleeve
    extra = a.uid != UID

    if a.reuse_daily and os.path.exists(DAILY):
        df = pd.read_parquet(DAILY)
        info = json.load(open(REPORT)).get("parse", {}) if os.path.exists(REPORT) else {}
    else:
        df, info = parse_all()
        df.to_parquet(DAILY, index=False)
    print("parsed", {k: v for k, v in info.items() if k != "months_with_error"}, flush=True)
    if a.parse_only:
        return

    entities, ent = build_entities(df)
    sessions = ent.pop("sessions")
    if a.dividends:                       # DIV1: dividend table only; prices untouched
        dv, counts = dividend_events(entities, sessions)
        dv.to_csv(DIVIDENDS, index=False)
        json.dump(counts, open(DIV_REPORT, "w"), indent=1)
        print("dividends", counts)
        return
    funds = {n for n, g in entities.items() if is_fund(n, g)}
    print("entities", ent["entities"], "renames", ent["renames_linked"],
          "reused", ent["reused_symbol_splits"], "funds", len(funds), flush=True)

    mem = membership(entities, sessions, funds)
    in_univ = set(mem["symbol"])
    print("membership rows", len(mem), "distinct names", len(in_univ), flush=True)

    os.makedirs(PRICES, exist_ok=True)
    if not extra:
        for f in glob.glob(os.path.join(PRICES, "*.parquet")):
            os.remove(f)
    ca = load_ca()
    stats = {"ca_records": 0, "ca_confirmed": 0, "ca_unconfirmed": 0,
             "ca_unconfirmed_examples": [], "nice_gap_adjusted": 0,
             "big_gap_left": 0, "big_gap_examples": []}
    adj = {}
    # also today's fixed-universe names, so a fixed-universe run on NSE prices
    # (data-source effect alone) has every stock it needs
    today = {x for x in known_sectors() if x in entities and x not in funds}
    for n in sorted(in_univ if extra else in_univ | today):
        path = os.path.join(PRICES, f"{n}.NS.parquet")
        if extra and os.path.exists(path):
            adj[n] = pd.read_parquet(path)          # already built for nse_dyn: keep it
            continue
        out, _ = adjust(entities[n], ca, stats, n)
        out.to_parquet(path)
        adj[n] = out
    if extra:
        sectors = known_sectors()
        last_sleeve = mem.sort_values("effective_from").groupby("symbol")["sleeve"].last()
        univ = pd.DataFrame({"symbol": sorted(in_univ)})
        univ["sector"] = [sectors.get(s, f"UNK-{s}") for s in univ["symbol"]]
        univ["sleeve"] = [last_sleeve[s] for s in univ["symbol"]]
        univ.to_csv(os.path.join(UNIV, f"{a.uid}.csv"), index=False)
        mem.to_csv(os.path.join(UNIV, f"{a.uid}.membership.csv"), index=False)
        last_day = pd.Timestamp(sessions[-1])
        rep = {"uid": a.uid, "ranks": [RANK_LO, RANK_HI], "names_ever": len(in_univ),
               "no_longer_trading": sum(adj[n].index[-1] < last_day - pd.Timedelta(days=30)
                                        for n in in_univ),
               "known_sector": int(sum(not x.startswith("UNK-") for x in univ["sector"])),
               "adjustment_new_names": stats}
        json.dump(rep, open(os.path.join(BT, "nse_history", f"build_report_{a.uid}.json"), "w"),
                  indent=1, default=str)
        print(json.dumps(rep, default=str)[:2000])
        return

    ev = structural_events(entities)
    ev.to_csv(os.path.join(BT, "nse_history", "structural_events.csv"), index=False)

    sectors = known_sectors()
    last_sleeve = mem.sort_values("effective_from").groupby("symbol")["sleeve"].last()
    univ = pd.DataFrame({"symbol": sorted(in_univ)})
    univ["sector"] = [sectors.get(s, f"UNK-{s}") for s in univ["symbol"]]
    univ["sleeve"] = [last_sleeve[s] for s in univ["symbol"]]
    univ.to_csv(os.path.join(UNIV, f"{UID}.csv"), index=False)
    mem.to_csv(os.path.join(UNIV, f"{UID}.membership.csv"), index=False)

    last_day = pd.Timestamp(sessions[-1])
    dead = [n for n in in_univ if adj[n].index[-1] < last_day - pd.Timedelta(days=30)]
    report = {
        "built_at": dt.datetime.now().isoformat(timespec="seconds"),
        "parse": info, "entities": ent, "funds_excluded": len(funds),
        "universe_names_ever": len(in_univ),
        "universe_names_no_longer_trading": len(dead),
        "names_with_known_sector": int(sum(not s.startswith("UNK-") for s in univ["sector"])),
        "reconstitutions": int(mem["effective_from"].nunique()),
        "first_effective": mem["effective_from"].min(), "last_effective": mem["effective_from"].max(),
        "adjustment": stats,
        "structural_events": int(len(ev)),
        "yfinance_comparison": compare_yf(adj),
    }
    json.dump(report, open(REPORT, "w"), indent=1, default=str)
    print(json.dumps({k: v for k, v in report.items() if k not in ("parse", "entities")},
                     indent=1, default=str)[:4000])


if __name__ == "__main__":
    sys.exit(main())
