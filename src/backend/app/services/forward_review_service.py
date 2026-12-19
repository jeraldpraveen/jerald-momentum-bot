"""Forward review (19 Dec 2026) — evidence from live weeks, not from backtests.

Two read-only reports, built from the durable journal, the ledger and cached
prices. Neither changes any rule; they collect evidence only (evaluation.md,
Phases 4 and 6).

1. X3 vs exit-all, per live RED spell — PROVISIONAL, not decision-grade.
   A spell is a run of X3 RED journal rows on consecutive Fridays (a missing
   week breaks it and is reported). Exit-all would have sold every holding on
   the Monday open after the spell's first RED Friday. X3's side:
   * closed spell — a holding listed in the GREEN row that ends the spell is
     worth its close that Friday; one that is gone was sold during the spell,
     at its ledger exit price;
   * ongoing spell — the LEDGER decides: EXITED = sold at its exit price
     (a Monday-Thursday stop counts at once), otherwise held at the latest close.
   Two figures are given:
   * gross — market value at the two realisations, nothing else;
   * net (approximate) — both sides as cash at the spell end: exit-all sale
     costs (backtest cost + slippage), the same cost to liquidate X3's held
     names, recorded or estimated exit charges, and parked-cash yield after
     the 30% income tax (from the Monday for exit-all; for X3's sales from the
     first Friday the name was missing, which understates X3's yield).
   Still left out: capital-gains tax (the two sides realise different gains)
   and what happens after the spell (re-entry timing).

2. Fill quality — DIRECTIONAL. Each ledger fill against a Yahoo reference
   price: buys and rank / regime exits against that day's Yahoo open, stop
   exits against the stop price. Broker fills, NSE prints and Yahoo bars can
   differ (and corporate actions shift Yahoo's history), so small samples do
   not justify changing the backtest's SLIPPAGE_BPS.
"""

from __future__ import annotations

import datetime as dt

import pandas as pd

from ..backtest import config as bt_config
from ..integrations import stock_prices
from ..repositories import journal_repository
from ..repositories import ledger_repository as ledger
from ..schemas.forward_review import (
    FillRow, FillSummary, ForwardReview, SpellHolding, SpellReview, VetoCase, VetoGroup,
    VetoReview,
)


def _date(s: str | None) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(s)[:10]) if s else None
    except ValueError:
        return None


def _open_after(df: pd.DataFrame | None, day: dt.date, *, same_day: bool = False):
    """Open of the first bar after `day` (or on it, with same_day)."""
    if df is None or df.empty:
        return None, None
    idx = df.index.date
    mask = idx >= day if same_day else idx > day
    if not mask.any():
        return None, None
    i = int(mask.argmax())
    return float(df["open"].iloc[i]), idx[i]


def _close_on_or_before(df: pd.DataFrame | None, day: dt.date):
    if df is None or df.empty:
        return None
    s = df[df.index.date <= day]
    return float(s["close"].iloc[-1]) if not s.empty else None


SALE_COST = (bt_config.COST_BPS + bt_config.SLIPPAGE_BPS) / 10_000   # per sale, as the backtest
PARK_YIELD = bt_config.CASH_YIELD_PCT / 100 * (1 - 0.30)              # after the 30% income tax
MIN_FOR_CALIBRATION = 30          # fills before the backtest assumption is worth revisiting


def _yield(amount: float, start: dt.date | None, end: dt.date) -> float:
    if not start or end <= start:
        return 0.0
    return amount * ((1 + PARK_YIELD) ** ((end - start).days / 365.25) - 1)


def _position(df: pd.DataFrame, symbol: str, start_day: dt.date) -> dict | None:
    """The ledger row for the position held at the spell start (latest entry on or before it)."""
    m = df[df["symbol"] == symbol]
    m = m[m["entry_date"].map(lambda d: (_date(d) or dt.date.max) <= start_day)]
    return m.iloc[-1].to_dict() if not m.empty else None


def _group(entries) -> list[tuple[object, object | None, object, str]]:
    """(start, end_row or None, last_red, problem). Consecutive Fridays only."""
    spells = []
    i = 0
    while i < len(entries):
        e = entries[i]
        if e.regime == "RED" and e.shadow_exit_all is not None:
            j = i
            while (j + 1 < len(entries) and entries[j + 1].regime == "RED"
                   and (_date(entries[j + 1].date) - _date(entries[j].date)).days == 7):
                j += 1
            nxt = entries[j + 1] if j + 1 < len(entries) else None
            problem = ""
            end = None
            if nxt is not None:
                gap = (_date(nxt.date) - _date(entries[j].date)).days
                if gap == 7 and nxt.regime == "GREEN":
                    end = nxt
                else:
                    problem = (f"journal gap: no row for the Friday after {entries[j].date} "
                               f"(next row is {nxt.date}); spell end unknown")
            spells.append((e, end, entries[j], problem))
            i = j + 1
        else:
            i += 1
    return spells


def red_spells(entries=None, ledger_df=None, prices=None, today: dt.date | None = None,
               ) -> list[SpellReview]:
    entries = list(reversed(entries if entries is not None else journal_repository.read_entries()))
    df = ledger_df if ledger_df is not None else ledger.load_ledger()
    today = today or dt.date.today()
    spells = _group(entries)
    if not spells:
        return []
    syms = sorted({h.symbol for s, _, _, _ in spells for h in s.shadow_exit_all.holdings})
    if prices is None:
        prices = stock_prices.get_prices([f"{s}.NS" for s in syms])
    out: list[SpellReview] = []
    for start, end, last_red, problem in spells:
        start_day = _date(start.date)
        closed = end is not None
        eval_day = _date(end.date) if closed else today
        listed_at_end = {h.symbol for h in end.holdings} if closed else None
        # For a closed spell: the first Friday each name was missing (approximate sale week).
        spell_rows = entries[entries.index(start): entries.index(last_red) + 1] + ([end] if end else [])
        rows: list[SpellHolding] = []
        net_ea = net_x3 = 0.0
        for h in start.shadow_exit_all.holdings:
            pdf = prices.get(f"{h.symbol}.NS")
            ea_px, ea_day = _open_after(pdf, start_day)
            row = SpellHolding(symbol=h.symbol, qty=h.qty, exit_all_price=ea_px,
                               exit_all_date=ea_day.isoformat() if ea_day else None)
            pos = _position(df, h.symbol, start_day)
            exited = bool(pos) and str(pos.get("status")) == "EXITED"
            sold = (h.symbol not in listed_at_end) if closed else exited
            sold_week = None
            if sold:
                row.x3_state = "sold"
                row.x3_price = ledger._num(pos.get("exit_price"), float) if pos else None
                if row.x3_price is None:
                    row.note = "sold, but the ledger has no exit price"
                if closed:
                    sold_week = next((_date(r.date) for r in spell_rows[1:]
                                      if h.symbol not in {x.symbol for x in r.holdings}), None)
            else:
                row.x3_state = "held"
                row.x3_price = _close_on_or_before(pdf, eval_day)
                if closed and exited is False and pos is None:
                    row.note = "no ledger row for this position"
            if h.qty and row.exit_all_price is not None:
                row.exit_all_value = round(h.qty * row.exit_all_price, 2)
                proceeds = row.exit_all_value * (1 - SALE_COST)
                net_ea += proceeds + _yield(proceeds, ea_day, eval_day)
            if h.qty and row.x3_price is not None:
                row.x3_value = round(h.qty * row.x3_price, 2)
                if sold:
                    ch = ledger._num(pos.get("exit_charges"), float) if pos else None
                    cash = row.x3_value - (ch if ch is not None
                                           else row.x3_value * bt_config.COST_BPS / 10_000)
                    net_x3 += cash + _yield(cash, sold_week, eval_day)
                else:
                    net_x3 += row.x3_value * (1 - SALE_COST)
            rows.append(row)
        complete = not problem and all(
            r.exit_all_value is not None and r.x3_value is not None for r in rows)
        ea = round(sum(r.exit_all_value or 0 for r in rows), 2)
        x3 = round(sum(r.x3_value or 0 for r in rows), 2)
        out.append(SpellReview(
            start=start.date, end=end.date if closed else None,
            red_weeks=1 + entries.index(last_red) - entries.index(start),
            status="closed" if closed else ("gap" if problem else "ongoing"),
            complete=complete, problem=problem, holdings=rows,
            exit_all_value=ea, x3_value=x3,
            x3_minus_exit_all=round(x3 - ea, 2) if complete else None,
            x3_minus_exit_all_pct=round((x3 / ea - 1) * 100, 2) if complete and ea else None,
            exit_all_net=round(net_ea, 2) if complete else None,
            x3_net=round(net_x3, 2) if complete else None,
            net_difference=round(net_x3 - net_ea, 2) if complete else None,
            net_difference_pct=round((net_x3 / net_ea - 1) * 100, 2) if complete and net_ea else None,
        ))
    return out


def fill_quality(ledger_df=None, prices=None) -> FillSummary:
    df = ledger_df if ledger_df is not None else ledger.load_ledger()
    recs = df.to_dict(orient="records")
    if prices is None:
        prices = stock_prices.get_prices(sorted({f"{r['symbol']}.NS" for r in recs}))
    rows: list[FillRow] = []
    for r in recs:
        sym = str(r["symbol"])
        pdf = prices.get(f"{sym}.NS")
        qty = ledger._num(r.get("qty"), int)
        entry_px = ledger._num(r.get("entry_price"), float)
        entry_day = _date(r.get("entry_date"))
        if entry_px and entry_day:
            ref, _ = _open_after(pdf, entry_day, same_day=True)
            ch = ledger._num(r.get("entry_charges"), float)
            rows.append(FillRow(
                symbol=sym, side="buy", date=entry_day.isoformat(), fill=entry_px,
                reference=ref, reference_kind="open",
                slippage_pct=round((entry_px / ref - 1) * 100, 3) if ref else None,
                charges_pct=round(ch / (qty * entry_px) * 100, 3) if ch and qty else None))
        exit_px = ledger._num(r.get("exit_price"), float)
        if str(r.get("status")) == "EXITED" and exit_px:
            reason = str(r.get("exit_reason") or "").lower()
            if "stop" in reason:
                ref = ledger._num(r.get("stop_price"), float)
                kind, day = "stop", None
            else:
                ref, day = _open_after(pdf, _date(r.get("marked_on")) or dt.date.max)
                kind = "open"
            ch = ledger._num(r.get("exit_charges"), float)
            rows.append(FillRow(
                symbol=sym, side="sell", date=day.isoformat() if day else None, fill=exit_px,
                reference=ref, reference_kind=kind, reason=reason,
                slippage_pct=round((1 - exit_px / ref) * 100, 3) if ref else None,
                charges_pct=round(ch / (qty * exit_px) * 100, 3) if ch and qty else None))

    def mean(xs):
        xs = [x for x in xs if x is not None]
        return round(sum(xs) / len(xs), 3) if xs else None

    buys = [x.slippage_pct for x in rows if x.side == "buy"]
    sells = [x.slippage_pct for x in rows if x.side == "sell"]
    return FillSummary(
        rows=rows, buys=len(buys), sells=len(sells),
        mean_buy_slippage_pct=mean(buys), mean_sell_slippage_pct=mean(sells),
        unmeasured=sum(1 for x in rows if x.slippage_pct is None),
        backtest_slippage_pct=bt_config.SLIPPAGE_BPS / 100,
        reference_source="Yahoo daily open (stops: the stop price)",
        enough_to_calibrate=len(buys) + len(sells) >= MIN_FOR_CALIBRATION,
        min_for_calibration=MIN_FOR_CALIBRATION)


# --- 3. veto tracking (19 Dec 2026) ---------------------------------------------

VETO_HORIZONS = (4, 13)              # weeks
VETO_MIN_CASES = 30                  # matured cases before a group is read at all
STOP_LOSS = 0.20                     # the live 20% entry stop

# Normalised rule names, by keyword in the journal's cited reason.
_RULES = [
    (("ASM", "GSM"), "NSE surveillance (ASM/GSM)"),
    (("pending corporate",), "pending corporate/regulatory action"),
    (("interest coverage",), "interest coverage (retired 9 Dec 2026)"),
    (("pledging",), "pledging (retired 11 Dec 2026)"),
    (("50-DMA",), "below 50-DMA"),
    (("20-DMA",), "over-extended vs 20-DMA"),
    (("RSI",), "RSI too high"),
    (("listed",), "listing age"),
    (("sector_cap",), "sector cap"),
    (("microcap_cap",), "microcap cap"),
]


def _rules(reasons: list[str]) -> list[str]:
    out: list[str] = []
    for r in reasons:
        name = next((n for keys, n in _RULES if any(k in r for k in keys)), r)
        if name not in out:
            out.append(name)
    return out


def _stop_adjusted(df: pd.DataFrame | None, friday: dt.date, weeks: int) -> float | None:
    """% return of a position bought at the Monday open after `friday`, held
    `weeks` weeks, cut at -20% if any low in the window reaches the stop.
    None unless THIS stock's own bars reach the horizon: a name that stopped
    trading mid-window is not measured on its stale last close."""
    entry, entry_day = _open_after(df, friday)
    if entry is None or entry <= 0:
        return None
    horizon = friday + dt.timedelta(days=7 * weeks)
    if df.index[-1].date() < horizon:
        return None
    w = df[(df.index.date >= entry_day) & (df.index.date <= horizon)]
    if w.empty:
        return None
    if float(w["low"].min()) <= entry * (1 - STOP_LOSS):
        return round(-STOP_LOSS * 100, 2)
    return round((float(w["close"].iloc[-1]) / entry - 1) * 100, 2)


def veto_review(entries=None, prices=None) -> VetoReview:
    entries = list(reversed(entries if entries is not None else journal_repository.read_entries()))
    # Episodes: the first week of each run of consecutive weekly strikes of a name.
    last_struck: dict[str, dt.date] = {}
    episodes: list[tuple[object, object]] = []          # (entry, strikeout)
    for e in entries:
        day = _date(e.date)
        for s in e.strikeouts:
            prev = last_struck.get(s.symbol)
            if prev is None or (day - prev).days > 7:
                episodes.append((e, s))
            last_struck[s.symbol] = day
    if not episodes:
        return VetoReview(min_cases=VETO_MIN_CASES)
    syms = sorted({s.symbol for _, s in episodes}
                  | {b.symbol for e, _ in episodes for b in e.buys})
    if prices is None:
        prices = stock_prices.get_prices([f"{s}.NS" for s in syms])
    # The newest bar of any series = how far the market data reaches. Used only
    # to tell "not yet due" from "this stock stopped trading", never to mature.
    market_last = max((df.index[-1].date() for df in prices.values() if df is not None
                       and not df.empty), default=dt.date.min)

    def ret(sym, friday, weeks):
        return _stop_adjusted(prices.get(f"{sym}.NS"), friday, weeks)

    def mean(xs):
        xs = [x for x in xs if x is not None]
        return round(sum(xs) / len(xs), 2) if xs else None

    cases: list[VetoCase] = []
    for e, s in episodes:
        friday = _date(e.date)
        buys = [b.symbol for b in e.buys]
        c = VetoCase(date=e.date, symbol=s.symbol, rank=s.rank, step=s.step,
                     rules=_rules(s.reasons), reasons=s.reasons)
        c.ret_4w, c.ret_13w = (ret(s.symbol, friday, w) for w in VETO_HORIZONS)
        notes: list[str] = []
        own = prices.get(f"{s.symbol}.NS")
        own_last = own.index[-1].date() if own is not None and not own.empty else None
        due = friday + dt.timedelta(days=7 * VETO_HORIZONS[0])
        if market_last >= due and (own_last is None or own_last < due):
            notes.append((f"no price after {own_last.isoformat()}" if own_last
                          else "no price data") + " — stopped trading or not covered; not measured")
        # The benchmark is complete or absent: if any selected buy cannot be
        # measured at a horizon, that week has no benchmark there (no silent
        # averaging over the survivors), and the case says how many were missing.
        for w, mine, attr in zip(VETO_HORIZONS, (c.ret_4w, c.ret_13w),
                                 ("buys_ret_4w", "buys_ret_13w")):
            rs = [ret(b, friday, w) for b in buys]
            if rs and all(r is not None for r in rs):
                setattr(c, attr, mean(rs))
            elif rs and mine is not None:
                notes.append(f"benchmark incomplete at {w}w: {sum(r is None for r in rs)} of "
                             f"{len(rs)} selected buys not measurable")
        if not buys and market_last >= due:
            notes.append("no selected buys that week — nothing to compare with")
        c.note = "; ".join(notes)
        cases.append(c)

    keys: dict[str, list[VetoCase]] = {}
    for c in cases:
        keys.setdefault(f"step: {c.step}", []).append(c)
        for r in c.rules:
            keys.setdefault(f"rule: {r}", []).append(c)
    groups: list[VetoGroup] = []
    for key, cs in keys.items():
        m4 = [c for c in cs if c.ret_4w is not None and c.buys_ret_4w is not None]
        m13 = [c for c in cs if c.ret_13w is not None and c.buys_ret_13w is not None]
        judged = m13 if m13 else m4
        attr = ("ret_13w", "buys_ret_13w") if m13 else ("ret_4w", "buys_ret_4w")
        helped = (round(sum(getattr(c, attr[0]) < getattr(c, attr[1]) for c in judged)
                        / len(judged), 3) if judged else None)
        groups.append(VetoGroup(
            key=key, cases=len(cs), matured_4w=len(m4), matured_13w=len(m13),
            mean_ret_4w=mean([c.ret_4w for c in m4]),
            mean_buys_ret_4w=mean([c.buys_ret_4w for c in m4]),
            mean_ret_13w=mean([c.ret_13w for c in m13]),
            mean_buys_ret_13w=mean([c.buys_ret_13w for c in m13]),
            helped_share=helped, readable=len(m13) >= VETO_MIN_CASES))
    groups.sort(key=lambda g: (not g.key.startswith("step:"), -g.cases, g.key))
    return VetoReview(cases=cases, groups=groups, min_cases=VETO_MIN_CASES)


def review() -> ForwardReview:
    return ForwardReview(red_spells=red_spells(), fills=fill_quality(), vetoes=veto_review())
