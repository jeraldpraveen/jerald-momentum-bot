"""The backtest engine — walks history one Friday at a time.

Every decision comes from `app.domain.strategy`, the same functions the live
Friday ritual calls. The engine only supplies point-in-time data and simulates
execution, so a change to a rule automatically changes both.

The week, mirroring the real ritual:
  Friday close  — regime gate; if GREEN: score, audit holdings, technical veto,
                  risk caps. Nothing is executed on Friday.
  Monday open   — sells first (rank exits, RED liquidation), then buys with the
                  freed cash. Stops go on at fill x 0.80.
  Mon-Fri       — if a daily LOW pierces a stop, the position is closed. The
                  fill is min(stop, that day's open), so a gap-down fills at the
                  gap, never optimistically at the stop.

SCOPE BOUNDARY — the fundamental veto (pledging, interest coverage, pending
actions) is NOT simulated: those values are not obtainable historically. The
Rulebook's own data-safeguard says an unverifiable check passes with a flag, so
the backtest applies exactly that. Results therefore reflect the price-and-
liquidity half of the strategy, and this is reported with every run.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
import logging
import math
import random

import numpy as np
import pandas as pd

from .. import config as app_config
from ..domain import scoring_formula
from ..domain import strategy
from ..domain.strategy.sectors import canonical_sector
from ..schemas.scanner import ScannerFilters
from . import benchmarks
from . import config as bt_config
from . import metrics as metrics_mod
from . import price_store, universe
from . import tax as tax_mod
from .costs import CostModel
from . import fundamentals_pit as fpit
from .portfolio import Portfolio

log = logging.getLogger(__name__)


def resample_weekly(daily: pd.DataFrame) -> pd.DataFrame:
    """Daily bars -> W-FRI candles (same aggregation as the live gate)."""
    weekly = daily.resample("W-FRI").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}
    ).dropna()
    weekly.index.name = "week_end"
    return weekly


class BacktestError(RuntimeError):
    """A run cannot proceed — missing data, empty universe, bad dates."""


def _next_session(index_days: list[dt.date], after: dt.date) -> dt.date | None:
    """The first trading day strictly after `after` (the Monday open)."""
    for d in index_days:
        if d > after:
            return d
    return None


def _open_price(df: pd.DataFrame | None, on: dt.date) -> float | None:
    if df is None or df.empty:
        return None
    # Callers pass a history already cut at `on`, so its rows for `on` are the
    # last ones; look only there rather than converting every row's date.
    tail = df.tail(3) if df.index[-1].date() == on else df
    rows = tail[tail.index.date == on]
    if rows.empty:
        return None
    price = float(rows["open"].iloc[0])
    return price if math.isfinite(price) and price > 0 else None


def _high_proximity(df: pd.DataFrame | None) -> float:
    """Last close / highest close of the last 252 sessions; -inf if unknown."""
    if df is None or len(df) < scoring_formula.CODE_DAYS["12m"]:
        return float("-inf")
    close = df["close"].iloc[-scoring_formula.CODE_DAYS["12m"]:]
    top = float(close.max())
    return float(close.iloc[-1]) / top if top > 0 else float("-inf")


def _info_discreteness(df: pd.DataFrame | None, window: int = 252) -> float:
    """Frog-in-the-pan ID (Da, Gurun & Warachka 2014) over `window` sessions.

    sign(return) x (% down days - % up days). Lower = the move came in many
    small steps (continuous); higher = a few jumps (discrete). NaN if unknown.
    """
    if df is None or len(df) < window + 1:
        return float("nan")
    close = df["close"].iloc[-(window + 1):]
    rets = close.pct_change().iloc[1:]
    total = float(close.iloc[-1] / close.iloc[0] - 1.0)
    pos, neg = float((rets > 0).mean()), float((rets < 0).mean())
    return float(np.sign(total)) * (neg - pos)


def _trend_r2(df: pd.DataFrame | None, window: int = 126) -> float:
    """R^2 of log(close) on time over `window` sessions; 0 if the trend is not up."""
    if df is None or len(df) < window:
        return float("nan")
    y = np.log(df["close"].iloc[-window:].to_numpy(dtype=float))
    if not np.all(np.isfinite(y)):
        return float("nan")
    x = np.arange(window, dtype=float)
    slope, intercept = np.polyfit(x, y, 1)
    if slope <= 0:
        return 0.0
    resid = y - (slope * x + intercept)
    ss_tot = float(((y - y.mean()) ** 2).sum())
    return 1.0 - float((resid ** 2).sum()) / ss_tot if ss_tot > 0 else 0.0


SMOOTHNESS_KINDS = {"id", "r2"}


def _residual_score(stock: tuple, index: tuple, friday: dt.date, rule: dict) -> float:
    """Residual momentum (Blitz, Huij & Martens 2011), market-model version.

    Weekly returns of the stock are regressed on the index's over the last
    `fit_weeks` (at least `min_weeks`). The score is the sum of the residuals
    over the formation window — weeks [t - form_weeks, t - skip_weeks) — divided
    by their standard deviation. NaN when history is too short.
    """
    fit, min_w = rule.get("fit_weeks", 156), rule.get("min_weeks", 104)
    form, skip = rule.get("form_weeks", 52), rule.get("skip_weeks", 4)
    cut = np.datetime64(friday, "D")
    sd, sv = stock
    idd, iv = index
    n_s = np.searchsorted(sd, cut, side="right")
    sd, sv = sd[:n_s], sv[:n_s]
    n_i = np.searchsorted(idd, cut, side="right")
    idd, iv = idd[:n_i], iv[:n_i]
    common, si, ii = np.intersect1d(sd, idd, return_indices=True)
    if len(common) < 2:
        return float("nan")
    s, m = sv[si][-(fit + 1):], iv[ii][-(fit + 1):]
    rs, rm = s[1:] / s[:-1] - 1.0, m[1:] / m[:-1] - 1.0
    if len(rs) < max(min_w, form) or not (np.all(np.isfinite(rs)) and np.all(np.isfinite(rm))):
        return float("nan")
    beta, alpha = np.polyfit(rm, rs, 1)
    resid = rs - (alpha + beta * rm)
    window = resid[len(resid) - form: len(resid) - skip] if skip else resid[-form:]
    sd_w = float(np.std(window, ddof=1))
    return float(window.sum() / sd_w) if sd_w > 0 else float("nan")


def _rerank_residual(candidates, weekly_closes, index_wk, friday, rule):
    """Replace the formula ranking with residual momentum. Eligibility rules are
    unchanged; a name the score cannot be computed for becomes ineligible."""
    for c in candidates:
        if not c.eligible:
            continue
        w = weekly_closes.get(c.symbol)
        score = _residual_score(w, index_wk, friday, rule) if w is not None else float("nan")
        if np.isfinite(score):
            c.score = round(score, 4)
        else:
            c.score, c.eligible = None, False
            c.flags = [*c.flags, "insufficient_history"]
        c.rank = None
    eligible = sorted([c for c in candidates if c.eligible], key=lambda c: -c.score)
    for i, c in enumerate(eligible, start=1):
        c.rank = i
    return eligible + [c for c in candidates if not c.eligible]


def _smooth_enough(df: pd.DataFrame | None, rule: dict) -> bool:
    """Research filter. id: keep if ID <= threshold. r2: keep if R^2 >= threshold.
    An unmeasurable name fails — a filter that cannot see the trend does not pass it."""
    if rule["kind"] == "id":
        v = _info_discreteness(df, rule.get("window", 252))
        return bool(np.isfinite(v) and v <= rule["threshold"])
    v = _trend_r2(df, rule.get("window", 126))
    return bool(np.isfinite(v) and v >= rule["threshold"])


def _strong_sectors(prices: dict, sector_of: dict, rule: dict) -> set[str]:
    """Research filter: the sectors in the top `top_frac` by median N-day return.

    Sector momentum = median `lookback`-day return of every universe member with
    enough history (point-in-time: `prices` is already cut at the Friday).
    Sectors with fewer than `min_members` measurable names are not ranked, so
    they never count as strong.
    """
    look = int(rule.get("lookback", 126))
    rets: dict[str, list[float]] = {}
    for t, df in prices.items():
        if df is None or len(df) <= look:
            continue
        c = df["close"].to_numpy(dtype=float)
        if c[-1 - look] > 0 and np.isfinite(c[-1]):
            rets.setdefault(sector_of.get(t[:-3], ""), []).append(c[-1] / c[-1 - look] - 1)
    med = {s: float(np.median(v)) for s, v in rets.items()
           if s and len(v) >= int(rule.get("min_members", 3))}
    ordered = sorted(med, key=med.get, reverse=True)
    keep = max(1, int(round(len(ordered) * float(rule["top_frac"]))))
    return set(ordered[:keep])


def _rs_above_average(df: pd.DataFrame | None, index_close: pd.Series, window: int) -> bool:
    """Research filter (Mansfield-style relative strength): the stock / index
    ratio sits above its own `window`-day average. Unmeasurable names fail."""
    if df is None or df.empty:
        return False
    s = df["close"]
    s = pd.Series(s.to_numpy(dtype=float), index=s.index.normalize().tz_localize(None)
                  if s.index.tz is not None else s.index.normalize())
    joined = pd.concat([s, index_close], axis=1, join="inner").dropna()
    if len(joined) < window:
        return False
    ratio = (joined.iloc[:, 0] / joined.iloc[:, 1]).to_numpy()[-window:]
    return bool(ratio[-1] > ratio.mean())


CPR_KINDS = {"above_tc", "above_tc_ascending"}


def _weekly_cpr(df: pd.DataFrame | None, friday: dt.date, weeks_back: int = 0):
    """Weekly Central Pivot Range (pivot, bottom, top) from the daily bars of
    the week ending `friday` (or `weeks_back` weeks earlier). None if empty."""
    if df is None or df.empty:
        return None
    hi = friday - dt.timedelta(days=7 * weeks_back)
    d = df[(df.index.date > hi - dt.timedelta(days=7)) & (df.index.date <= hi)]
    if d.empty:
        return None
    h, l, c = float(d["high"].max()), float(d["low"].min()), float(d["close"].iloc[-1])
    if not all(map(math.isfinite, (h, l, c))):
        return None
    p, bc = (h + l + c) / 3, (h + l) / 2
    tc = 2 * p - bc
    return p, min(bc, tc), max(bc, tc)


def _cpr_allows(df: pd.DataFrame | None, friday: dt.date, monday_open: float,
                rule: dict) -> bool:
    """Research entry filter: Monday's open must clear the top of the CPR built
    from the week just ended; 'ascending' also needs that pivot above the
    previous week's. An unmeasurable name fails."""
    cur = _weekly_cpr(df, friday)
    if cur is None or not monday_open > cur[2]:
        return False
    if rule["kind"] == "above_tc_ascending":
        prev = _weekly_cpr(df, friday, weeks_back=1)
        return prev is not None and cur[0] > prev[0]
    return True


def _fib_retracement(df: pd.DataFrame | None, window: int = 126) -> float:
    """How far the last close has given back the latest swing, as a fraction:
    swing high = highest close in the window, swing low = lowest close before
    it. 0 = at the high, 1 = back at the low. NaN if unmeasurable."""
    if df is None or len(df) < window:
        return float("nan")
    c = df["close"].to_numpy(dtype=float)[-window:]
    if not np.isfinite(c).all():
        return float("nan")
    k = int(np.argmax(c))
    if k == 0:
        return float("nan")                   # no swing low before the high
    hi, lo = c[k], float(c[:k].min())         # argmax is the FIRST max, so lo < hi
    return float((hi - c[-1]) / (hi - lo))


def _slow_sell(sym: str, e: dict, day: dt.date, done: bool) -> dict:
    """One capacity-limited sale, for the CAP1/CAP2 slow-sales diagnostics.
    `e` already counts the session on `day`."""
    return {"symbol": sym, "reason": e["reason"], "started": e["since"].isoformat(),
            "last_day": day.isoformat(), "sessions": e["sessions"],
            "unlocked_sessions": e["unlocked"], "proxy_sessions": e["proxy"],
            "done": done, "zero_capacity_sessions": e["zero_days"],
            "start_value": round(e["start_value"], 2),
            "start_capacity": round(e["start_cap"], 2) if math.isfinite(e["start_cap"]) else None,
            "value_over_capacity": round(e["start_value"] / e["start_cap"], 1)
            if 0 < e["start_cap"] < math.inf else None}


def _exit_record(e: dict, day: dt.date, done: bool, delisted: bool = False) -> dict:
    """Finish one TAIL1 exit record (TAIL1 clarification 1 for the portfolio hit)."""
    sold = e.pop("gross")
    out = {**e, "exit_date": day.isoformat(), "done": done,
           "delisted_while_selling": delisted and e["reason"] != "delisted",
           "proceeds": round(e["proceeds"], 2)}
    out["exit_price"] = round(sold / e["qty"], 4) if e["qty"] else None
    out["return_from_entry_pct"] = round((e["proceeds"] / e["basis"] - 1) * 100, 2) \
        if e["basis"] > 0 else None
    out["loss_after_trigger_pct"] = round((sold / e["qty"] / e["trigger_ref"] - 1) * 100, 2) \
        if e["qty"] and e["trigger_ref"] > 0 else None
    out["portfolio_hit_pct"] = round((e["proceeds"] - e["trigger_value"]) / e["equity_pre"] * 100, 3) \
        if e["equity_pre"] > 0 else None
    return out


def _lower_lock(df: pd.DataFrame | None, day: dt.date) -> bool:
    """CAP2 lower-lock proxy for `day`, from that day's bar and the previous
    close only: zero volume, or high = low with a close below the previous close."""
    if df is None or len(df) < 2 or df.index[-1].date() != day:
        return False                        # no bar today: capacity is zero anyway
    bar, prev = df.iloc[-1], df.iloc[-2]
    if not float(bar["volume"]) > 0:
        return True
    return abs(float(bar["high"]) - float(bar["low"])) < 1e-9 \
        and float(bar["close"]) < float(prev["close"])


def run_backtest(*, price_source: str = "yfinance", **kw) -> dict:
    """Simulate the strategy week by week. Returns a result dict (JSON-ready).

    `price_source="nse"` reads stock bars from the NSE bhavcopy store
    (survivorship-free research data) instead of the yfinance cache.
    """
    if price_source not in bt_config.PRICE_SOURCES:
        raise BacktestError(f"Unknown price_source {price_source!r}; "
                            f"use one of {bt_config.PRICE_SOURCES}.")
    price_store.set_source(bt_config.NSE_PRICES_DIR if price_source == "nse" else None)
    try:
        result = _run_backtest(**kw)
    finally:
        price_store.set_source(None)
    result["config"]["price_source"] = price_source
    return result


def _run_backtest(
    *,
    universe_id: str,
    index_id: str = app_config.DEFAULT_INDEX_ID,
    filter_id: str = app_config.DEFAULT_FILTER_ID,
    formula: str = scoring_formula.DEFAULT_FORMULA,
    start: dt.date | None = None,
    end: dt.date | None = None,
    starting_capital: float = bt_config.STARTING_CAPITAL,
    position_weight_pct: float = bt_config.POSITION_WEIGHT_PCT,
    stop_multiplier: float = bt_config.STOP_MULTIPLIER,
    cost_bps: float = bt_config.COST_BPS,
    slippage_bps: float = bt_config.SLIPPAGE_BPS,
    rank_exit_threshold: int | None = None,
    veto_rank_window: int | None = None,
    alt_asset_id: str | None = None,
    alt_allocation_pct: float = 100.0,
    cash_yield_pct: float = bt_config.CASH_YIELD_PCT,
    benchmark_id: str | None = None,
    apply_tax: bool = bt_config.APPLY_TAX,
    apply_technical_veto: bool = bt_config.APPLY_TECHNICAL_VETO,
    selection: str = bt_config.SELECTION,
    random_seed: int = 0,
    random_exit_pct: float = bt_config.RANDOM_EXIT_PCT,
    min_high_proximity: float | None = None,
    smoothness: dict | None = None,
    ranking: dict | None = None,
    sector_momentum: dict | None = None,
    relative_strength: dict | None = None,
    renko: dict | None = None,
    technical_overrides: dict | None = None,
    red_action: str = "exit_all",
    red_tighten_pct: float = 10.0,
    red_trim_pct: float = 50.0,
    cpr: dict | None = None,
    fibonacci: dict | None = None,
    reentry: dict | None = None,
    fundamental_filter: dict | None = None,
    delist_after_days: int | None = None,
    delist_loss_pct: float = 0.0,
    shared_unknown_sector: bool = False,
    pending_action_veto: dict | None = None,
    pledge_veto: dict | None = None,
    cash_tiers: list | None = None,
    rebound_mode: dict | None = None,
    contribution: dict | None = None,
    capacity: dict | None = None,
    dividends: dict | None = None,
    progress=None,
) -> dict:
    # Research: idle cash earns by tiers instead of one flat yield, e.g. a
    # home-loan overdraft (interest saved: tax-free, up to the loan balance)
    # and a taxed liquid fund above it. Each tier: {"upto": rupees of cash
    # covered by this and earlier tiers (None = no limit), "pct", "taxed"}.
    tiers = None
    if cash_tiers is not None:
        tiers, prev = [], 0.0
        for t in cash_tiers:
            upto = t.get("upto")
            if upto is not None and float(upto) <= prev:
                raise BacktestError("cash_tiers 'upto' must increase.")
            tiers.append((None if upto is None else float(upto),
                          (1 + float(t["pct"]) / 100) ** (1 / metrics_mod.WEEKS_PER_YEAR) - 1,
                          bool(t.get("taxed", True))))
            if upto is None:
                break
            prev = float(upto)
    # Research: "rebound mode". When the regime turns GREEN after a RED spell in
    # which the benchmark fell at least fall_pct from its 52-week high (checked
    # each RED Friday, point-in-time), the technical veto is switched off for
    # `weeks` Fridays counted from that first GREEN week, then back on.
    if rebound_mode is not None:
        if float(rebound_mode.get("fall_pct", 0)) <= 0 or int(rebound_mode.get("weeks", 0)) < 1:
            raise BacktestError("rebound_mode needs fall_pct > 0 and weeks >= 1.")
    # Research: monthly contributions ("SIP"). `amount` rupees land in cash on
    # the first Friday of every calendar month after the start, before that
    # week's decisions, so new buys (10% of equity) are sized on the larger
    # total. `topup` says what else the new money does, in the first GREEN
    # week on or after the deposit, after the week's ranked buys:
    #   none   - nothing (as the live system: money waits for open slots)
    #   below  - top up every holding worth < band x target back to target
    #   ranked - as below, only holdings ranked <= rank_max this week
    #   reset  - as below, and also trim holdings worth > target / band
    # A topped-up stop is max(old stop, new average cost x stop_multiplier).
    # Returns are then time-weighted (unit NAV) and money-weighted (XIRR).
    SIP_MODES = {"none", "below", "ranked", "reset"}
    if contribution is not None:
        if float(contribution.get("amount", 0)) <= 0:
            raise BacktestError("contribution needs amount > 0.")
        if contribution.get("topup", "none") not in SIP_MODES:
            raise BacktestError(f"contribution topup must be one of {sorted(SIP_MODES)}.")
        if not 0 < float(contribution.get("band", 0.9)) <= 1:
            raise BacktestError("contribution band must be in (0, 1].")
        if contribution.get("topup") == "ranked" and int(contribution.get("rank_max", 0)) < 1:
            raise BacktestError("contribution topup 'ranked' needs rank_max >= 1.")
    sip_units = 1.0                    # NAV starts at starting_capital
    sip_flows: list[tuple[dt.date, float]] = []
    sip_pending = False
    sip_topups = sip_trims = 0
    sip_cash_frac: list[float] = []
    # Research: execution capacity (CAP1, 19 Dec 2026). Each order's daily
    # capacity = participation_pct % of the LOWER of that day's traded value
    # (close x volume) and the median daily traded value over the
    # `median_window` sessions before the decision Friday. Buys fill up to it
    # (the rest is dropped); with `sells` on, a sale above it is spread over the
    # following sessions at each day's open, the position staying exposed.
    if capacity is not None:
        if not 0 < float(capacity.get("participation_pct", 0)) <= 100:
            raise BacktestError("capacity needs participation_pct in (0, 100].")
        if int(capacity.get("median_window", 20)) < 1:
            raise BacktestError("capacity median_window must be >= 1.")
        if float(capacity.get("slip_step_bps", 0)) < 0:
            raise BacktestError("capacity slip_step_bps must be >= 0.")
    cap_stats = {"planned_buy_value": 0.0, "lost_buy_value": 0.0, "partial_buys": 0,
                 "skipped_buys": 0, "capped_sells": 0, "sell_sessions": [], "slow_sells": [], "lock_sales": [], "thin_sales": [],
                 "max_order_pct_of_day_value": 0.0, "buys_blocked_by_unfinished_exits": 0,
                 "max_positions_after_buys": 0, "max_sector_count": 0, "max_microcap_count": 0}
    sell_queue: dict[str, dict] = {}       # sym -> {"since", "last", "reason", "friday", "sessions"}

    def cap_value(sym: str, day: dt.date, friday: dt.date) -> tuple[float, float]:
        """(capacity in rupees, that day's traded value) for one stock on `day`."""
        d = price_store.get(f"{sym}.NS", as_of=day)   # held or candidate: always priced
        bar = d[d.index.date == day]
        day_tv = float((bar["close"] * bar["volume"]).iloc[-1]) if len(bar) else 0.0
        hist = d[d.index.date <= friday].tail(int(capacity.get("median_window", 20)))
        med = float((hist["close"] * hist["volume"]).median()) if len(hist) else 0.0
        if capacity.get("no_volume_cap"):           # TAIL1: full size, lock proxy only
            return math.inf, day_tv
        cap = float(capacity["participation_pct"]) / 100 * max(0.0, min(day_tv, med))
        return (cap if math.isfinite(cap) else 0.0), day_tv

    # TAIL1 per-exit log: one record per exit, from trigger to the last tranche.
    exit_log: list[dict] = []
    exit_open: dict[str, dict] = {}

    def pre_exit_equity(day: dt.date, sym: str, value_at_ref: float) -> float:
        """Cash + every holding at `day`'s open (last close if no bar that day),
        the exiting one at its trigger reference: before any sale that day."""
        eq = pf.cash + value_at_ref
        for s2, h2 in pf.holdings.items():
            if s2 == sym:
                continue
            last = price_store.get(f"{s2}.NS", as_of=day).iloc[-1]   # held: always priced
            px = float(last["open"]) if last.name.date() == day else float(last["close"])
            eq += h2.qty * px
        return eq

    def log_trigger(sym: str, ref: float, day: dt.date, reason: str, locked: bool) -> None:
        if capacity is None or not capacity.get("exit_log") or sym in exit_open:
            return
        h = pf.holdings[sym]
        trig_ref = h.stop_price if reason == "stop_hit" else ref
        exit_open[sym] = {
            "symbol": sym, "reason": reason, "entry_date": h.entry_date.isoformat(),
            "entry_price": round(h.entry_price, 4), "basis": round(h.basis(), 2), "qty": h.qty,
            "trigger_date": day.isoformat(), "trigger_ref": round(trig_ref, 4),
            "trigger_value": round(h.qty * trig_ref, 2),
            "equity_pre": round(pre_exit_equity(day, sym, h.qty * trig_ref), 2),
            "proxy_on_trigger": locked, "proxy_sessions": 0, "gross": 0.0, "proceeds": 0.0}

    def log_tranche(sym: str, tr, day: dt.date, locked: bool, delisted: bool = False) -> None:
        e = exit_open.get(sym)
        if e is None:
            return
        e["proxy_sessions"] += 1 if locked else 0
        if tr:
            e["gross"] += tr.value
            e["proceeds"] += tr.value - tr.charges
        if sym not in pf.holdings:
            exit_log.append(_exit_record(exit_open.pop(sym), day, done=True, delisted=delisted))

    def note_order(value: float, day_tv: float) -> None:
        if day_tv > 0:
            cap_stats["max_order_pct_of_day_value"] = max(
                cap_stats["max_order_pct_of_day_value"], value / day_tv * 100)

    def sell_capped(sym: str, ref: float, day: dt.date, friday: dt.date, reason: str) -> float:
        """Sell what today's capacity allows (all of it when uncapped); queue the
        rest for the following sessions. Returns the rupee value traded.
        CAP2 (`lock_proxy`): nothing sells on a lower-lock proxy session; with
        `slip_step_bps` (CAP2b) the k-th unlocked selling session's reference
        price is cut by step x (k - 1) bps before the base slippage."""
        h = pf.holdings[sym]                     # callers only pass held symbols
        if capacity is None or not capacity.get("sells", True):
            tr = pf.sell(sym, ref, day, reason=reason, fill_price=pf.costs.fill_price(ref, "sell"))
            return tr.value if tr else 0.0
        q_entry = sell_queue.get(sym)
        locked = bool(capacity.get("lock_proxy")) and _lower_lock(
            price_store.get(f"{sym}.NS", as_of=day), day)
        k = (q_entry["unlocked"] if q_entry else 0) + 1      # this unlocked session's number
        step = float(capacity.get("slip_step_bps", 0))
        if step and not locked:
            ref = ref * (1 - step * (k - 1) / 10_000)
        fill = pf.costs.fill_price(ref, "sell")
        cap, day_tv = cap_value(sym, day, friday)
        q = 0 if locked else (h.qty if math.isinf(cap) else (int(cap // fill) if fill > 0 else 0))
        if q_entry is None:
            log_trigger(sym, ref, day, reason, locked)
        if q >= h.qty:
            tr = pf.sell(sym, ref, day, reason=reason, fill_price=fill)
            if q_entry is not None:
                q_entry["sessions"] += 1
                q_entry["unlocked"] += 1
                cap_stats["sell_sessions"].append(q_entry["sessions"])
                cap_stats["lock_sales" if q_entry["proxy"] else "thin_sales"].append(
                    q_entry["unlocked"])
                if q_entry["sessions"] > 5 or q_entry["proxy"]:   # diagnostic: slow or locked
                    cap_stats["slow_sells"].append(_slow_sell(sym, q_entry, day, done=True))
                sell_queue.pop(sym, None)
            elif tr:
                cap_stats["sell_sessions"].append(1)
        else:
            tr = pf.trim(sym, (q + 0.5) / h.qty, ref, day, reason=reason) if q >= 1 else None
            if q_entry is None:
                cap_stats["capped_sells"] += 1
                sell_queue[sym] = q_entry = {
                    "since": day, "last": day, "reason": reason, "friday": friday,
                    "sessions": 0, "unlocked": 0, "proxy": 0, "zero_days": 0,
                    "start_value": h.qty * fill, "start_cap": cap}
            q_entry["last"] = day
            q_entry["sessions"] += 1
            q_entry["proxy" if locked else "unlocked"] += 1
            q_entry["zero_days"] += 0 if q >= 1 else 1
        log_tranche(sym, tr, day, locked)
        if tr:
            note_order(tr.value, day_tv)
        return tr.value if tr else 0.0
    rb_worst, rb_until, rb_prev = 0.0, -1, None
    rb_triggers: list[dict] = []
    rb_weeks_off = 0
    fund_pit = None
    if fundamental_filter is not None:
        if not fundamental_filter or not set(fundamental_filter) <= set(fpit.FILTER_KEYS):
            raise BacktestError(
                f"fundamental_filter may only set {sorted(fpit.FILTER_KEYS)} (at least one).")
        fund_pit = fpit.FundamentalsPIT()
    fund_checked = fund_struck = fund_unknown = 0
    if reentry is not None and reentry.get("max_wait_weeks") is not None \
            and int(reentry["max_wait_weeks"]) < 1:
        raise BacktestError("A re-entry wait window must be at least 1 week (or None).")
    if sector_momentum is not None and not 0 < float(sector_momentum.get("top_frac", 0)) <= 1:
        raise BacktestError("A sector-momentum filter needs top_frac in (0, 1].")
    if relative_strength is not None and int(relative_strength.get("window", 0)) < 2:
        raise BacktestError("A relative-strength filter needs a window of at least 2 days.")
    if red_action not in RED_ACTIONS:
        raise BacktestError(f"Unknown red_action {red_action!r}; use one of {sorted(RED_ACTIONS)}.")
    if not 0 < red_trim_pct < 100:
        raise BacktestError("red_trim_pct must be between 0 and 100.")
    if not 0 < red_tighten_pct < 100:
        raise BacktestError("red_tighten_pct must be between 0 and 100.")
    if technical_overrides is not None and not set(technical_overrides) <= TECHNICAL_KNOBS:
        raise BacktestError(f"technical_overrides may only set {sorted(TECHNICAL_KNOBS)}.")
    if cpr is not None and cpr.get("kind") not in CPR_KINDS:
        raise BacktestError(f"Unknown CPR rule; use one of {sorted(CPR_KINDS)}.")
    if fibonacci is not None and not (
            0 <= float(fibonacci.get("min", -1)) < float(fibonacci.get("max", -1)) <= 1):
        raise BacktestError("A Fibonacci filter needs 0 <= min < max <= 1.")
    if renko is not None:
        if renko.get("kind") not in RENKO_KINDS:
            raise BacktestError(f"Unknown Renko kind; use one of {sorted(RENKO_KINDS)}.")
        if renko["kind"] == "pct" and not 0 < float(renko.get("brick_pct", 0)) < 100:
            raise BacktestError("A percentage Renko exit needs 0 < brick_pct < 100.")
        if int(renko.get("reversal", 2)) < 1:
            raise BacktestError("A Renko reversal must be at least 1 brick.")
    if smoothness is not None:
        if smoothness.get("kind") not in SMOOTHNESS_KINDS:
            raise BacktestError(f"Unknown smoothness kind; use one of {sorted(SMOOTHNESS_KINDS)}.")
        if "threshold" not in smoothness:
            raise BacktestError("A smoothness filter needs a threshold.")
    if ranking is not None and ranking.get("kind") != "residual":
        raise BacktestError("Unknown ranking kind; the only research ranking is 'residual'.")
    if selection not in bt_config.SELECTIONS:
        raise BacktestError(f"Unknown selection {selection!r}; use one of {bt_config.SELECTIONS}.")
    rng = random.Random(random_seed)

    members = universe.load(universe_id)
    if not members:
        raise BacktestError(f"Universe {universe_id!r} is empty.")
    # Point-in-time membership (survivorship-free universes): each week only
    # that week's members are ranked; holdings that leave are exited as
    # "dropped", exactly as the live audit treats a name leaving its index.
    schedule = universe.load_membership(universe_id)
    if delist_after_days is not None and delist_after_days < 1:
        raise BacktestError("delist_after_days must be at least 1 (or None).")
    if not 0 <= delist_loss_pct <= 100:
        raise BacktestError("delist_loss_pct must be between 0 and 100.")
    delisted_n = 0
    pledges: dict[str, list[tuple[dt.date, float | None]]] = {}
    pledge_struck = pledge_known = pledge_unknown = 0
    if pledge_veto is not None:
        # Research veto (Strategy 2.9 check 1): strike a buy whose latest
        # shareholding filing VISIBLE before this Friday shows promoter
        # pledging above max_pct. No filing / no number -> unknown -> passes.
        p_max = float(pledge_veto.get("max_pct", -1))
        p_basis = pledge_veto.get("basis", "promoter")
        if not 0 <= p_max <= 100 or p_basis not in ("promoter", "total"):
            raise BacktestError("pledge_veto needs 0 <= max_pct <= 100 and basis promoter|total.")
        if not bt_config.PLEDGE_DATA.exists():
            raise BacktestError("No pledge data file; run research/build_pledges.py.")
        pdf = pd.read_csv(bt_config.PLEDGE_DATA, dtype={"symbol": str})
        col = "pledge_pct_promoter" if p_basis == "promoter" else "pledge_pct_total"
        for r in pdf.sort_values("visible").itertuples():
            v = getattr(r, col)
            pledges.setdefault(str(r.symbol).upper(), []).append(
                (dt.date.fromisoformat(str(r.visible)[:10]), None if pd.isna(v) else float(v)))
    pending_events: dict[str, list[tuple[dt.date, str]]] = {}
    pending_struck = 0
    if pending_action_veto is not None:
        # Research veto (Strategy 2.9.6 rules 1 and 4, structured part only):
        # strike a buy whose stock has a scheme / demerger / rights ex-date in
        # the next `window_days`. NSE's list has no announcement dates, so the
        # window stands in for "announced but not finished".
        window = int(pending_action_veto.get("window_days", 0))
        kinds = set(pending_action_veto.get("kinds", ["scheme", "rights"]))
        if window < 1:
            raise BacktestError("pending_action_veto needs window_days >= 1.")
        if not bt_config.STRUCTURAL_EVENTS.exists():
            raise BacktestError("No structural-events file; run build_nse_universe.py.")
        ev = pd.read_csv(bt_config.STRUCTURAL_EVENTS, dtype={"symbol": str})
        for r in ev.itertuples():
            if r.kind in kinds:
                pending_events.setdefault(str(r.symbol).upper(), []).append(
                    (dt.date.fromisoformat(r.ex_date), r.kind))

    index_opt = app_config.get_index_option(index_id)
    filt = app_config.get_filter_option(filter_id)
    compiled = scoring_formula.compile_formula(formula)
    costs = CostModel(cost_bps=cost_bps, slippage_bps=slippage_bps)
    rank_exit_threshold = rank_exit_threshold or app_config.RANK_EXIT_THRESHOLD
    veto_rank_window = veto_rank_window or app_config.VETO_RANK_WINDOW

    alt_opt = app_config.get_alt_asset_option(alt_asset_id)
    alt_ticker = alt_opt.ticker if alt_opt else None

    index_daily = price_store.load(index_opt.ticker)
    if index_daily is None or index_daily.empty:
        raise BacktestError(
            f"No cached history for the index {index_opt.ticker}. Fetch prices first.")

    # Resolve the benchmark BEFORE walking the weeks: a missing total-return
    # file should fail in a second, not after a two-hour run.
    try:
        bench_opt = benchmarks.get_option(benchmark_id, index_opt)
        bench_daily = benchmarks.series(bench_opt)
    except benchmarks.BenchmarkError as exc:
        raise BacktestError(str(exc)) from exc

    index_weekly = resample_weekly(index_daily)
    index_days = [d.date() for d in index_daily.index]

    # Warm-up: the score needs a year of candles before the first decision.
    warmup_end = index_days[0] + dt.timedelta(days=bt_config.MIN_WARMUP_DAYS)
    fridays = [d.date() for d in index_weekly.index[1:]]
    fridays = [f for f in fridays if f >= warmup_end and f <= index_days[-1]]
    if start:
        fridays = [f for f in fridays if f >= start]
    if end:
        fridays = [f for f in fridays if f <= end]
    if len(fridays) < 2:
        raise BacktestError(
            "No tradable weeks in that range — at least two weekly marks are needed.")

    # Silently starting later than asked is how a "2010-2026" run quietly became
    # a 2025 run. Record the clip so it is reported with the result.
    # Only the WARM-UP floor counts as a clip. A start of Wednesday the 1st
    # naturally becomes Friday the 3rd — that is the weekly rebalance grid, not
    # a data limitation, and warning about it would cry wolf.
    clipped = None
    if start and start < warmup_end:
        clipped = (
            f"Requested start {start.isoformat()} was moved to {fridays[0].isoformat()}: "
            f"the regime index {index_opt.label} ({index_opt.ticker}) has data only from "
            f"{index_days[0].isoformat()}, plus a {bt_config.MIN_WARMUP_DAYS}-day warm-up the "
            "score needs. Choose an index with longer history (NIFTY 500 goes back to 2005) "
            "to test earlier periods."
        )
        log.warning(clipped)

    bench_weekly = bench_daily.resample("W-FRI").last().reindex(pd.to_datetime(fridays))
    if bench_weekly.isna().any():
        raise BacktestError(
            f"The benchmark {bench_opt.label} has missing weekly data between "
            f"{fridays[0].isoformat()} and {fridays[-1].isoformat()}. "
            "Pick a fully covered date range or another benchmark.")

    tickers = [m.ticker for m in members]
    weekly_closes = None
    if ranking is not None:
        # Research ranking: weekly (W-FRI) closes, built once. A W-FRI bar holds
        # only sessions up to its Friday, so slicing by date stays point-in-time.
        weekly_closes = {}
        for t in tickers:
            d = price_store.load(t)
            if d is not None and not d.empty:
                w = d["close"].resample("W-FRI").last().dropna()
                weekly_closes[t[:-3]] = (w.index.values.astype("datetime64[D]"),
                                         w.to_numpy(dtype=float))
        iw = index_weekly["close"]
        index_wk = (iw.index.values.astype("datetime64[D]"), iw.to_numpy(dtype=float))
    sector_of = {m.symbol: m.sector for m in members}
    if shared_unknown_sector:
        # Sensitivity: names with no known sector share ONE bucket for the cap.
        sector_of = {s: ("UNKNOWN" if sec.startswith("UNK-") else sec)
                     for s, sec in sector_of.items()}
        members = [universe.UniverseMember(m.symbol, sector_of[m.symbol], m.sleeve)
                   for m in members]
    sleeve_of = {m.symbol: m.sleeve for m in members}
    micro = universe.microcap_symbols(members)
    week_members, week_tickers = members, tickers

    trimmed: set[str] = set()          # red_action='half': names cut to half this RED spell
    # reentry research knob: anchor = the entry fill of a name's last RANKED buy;
    # after any exit the name waits (pending) for price to come back to it.
    anchor: dict[str, float] = {}
    pending: dict[str, tuple[float, str, dt.date]] = {}   # sym -> (price, "up"|"down", since)
    reentered: set[str] = set()        # held as a re-entry: no rank exit, stop only
    n_trades_seen = 0
    weekly_cash_yield = (1 + cash_yield_pct / 100) ** (1 / metrics_mod.WEEKS_PER_YEAR) - 1
    cash_tier_free = 0.0
    pf = Portfolio(cash=starting_capital, costs=costs,
                   tax=tax_mod.TaxLedger() if apply_tax else None)
    # DIV1 (declared 21 Dec 2026): cash dividends. Recognised on the ex-date for
    # the shares held at the close of the session before it, net of the slab-rate
    # tax, as a receivable; paid into cash `delay_days` later (at the first Friday
    # mark on or after it, after that week's interest). Decisions never see them.
    div_events: list[tuple[dt.date, str, float, str]] = []
    div_receivables: list[tuple[dt.date, float]] = []
    div_stats = {"credited": 0, "gross": 0.0, "tax": 0.0, "net": 0.0, "paid": 0.0, "audit": []}
    if dividends is not None:
        if int(dividends.get("delay_days", 30)) < 0:
            raise BacktestError("dividends delay_days must be >= 0.")
        if not bt_config.DIVIDEND_EVENTS.exists():
            raise BacktestError(f"No dividend events file at {bt_config.DIVIDEND_EVENTS}; "
                                "run research/build_nse_universe.py --dividends.")
        only = {(str(a), str(b)) for a, b in dividends.get("only", [])}
        dv = pd.read_csv(bt_config.DIVIDEND_EVENTS)
        dv = dv[dv["status"] == "credited"]
        for r in dv.itertuples():
            if only and (r.entity, r.ex_date) not in only:
                continue
            div_events.append((dt.date.fromisoformat(r.ex_date), r.entity,
                               float(r.per_adj_share), str(r.record_date)))
        div_events.sort()
    div_next = 0
    mark_prices: dict[str, float] = {}
    mark_date = fridays[-1]
    equity_rows: list[dict] = [{
        "date": fridays[0].isoformat(), "equity": round(starting_capital, 2),
        "cash": round(starting_capital, 2), "positions": 0, "regime": "CASH",
        "alt_value": 0.0,
    }]
    weekly_log: list[dict] = []
    exposure: list[bool] = [False]
    traded_value = 0.0

    for i, friday in enumerate(fridays[:-1]):
        if progress and i % 10 == 0:
            progress(i, len(fridays), friday)
        div_trade_mark = len(pf.trades)        # DIV1: this week's trades start here

        if contribution is not None and i > 0 and friday.month != fridays[i - 1].month:
            amt = float(contribution["amount"])
            nav = equity_rows[-1]["equity"] / sip_units      # marked at this Friday
            sip_units += amt / nav
            pf.cash += amt
            sip_flows.append((friday, amt))
            sip_pending = True

        # --- Friday close: decide -----------------------------------------
        weekly_slice = index_weekly[index_weekly.index.date <= friday]
        regime, line_label, line_value = strategy.decide_regime(weekly_slice, filt)
        if rebound_mode is not None:
            if regime == strategy.RED:
                win = bench_daily.loc[pd.Timestamp(friday - dt.timedelta(days=365)):
                                      pd.Timestamp(friday)]
                if len(win):
                    rb_worst = min(rb_worst, float(win.iloc[-1]) / float(win.max()) - 1)
            elif rb_prev == strategy.RED:
                if rb_worst <= -float(rebound_mode["fall_pct"]) / 100:
                    rb_until = i + int(rebound_mode["weeks"])
                    rb_triggers.append({"date": friday.isoformat(),
                                        "spell_fall_pct": round(rb_worst * 100, 1)})
                rb_worst = 0.0
            rb_prev = regime

        if schedule is not None:
            active = universe.active_on(schedule, friday)
            week_members = [m for m in members if m.symbol in active]
            week_tickers = sorted({m.ticker for m in week_members}
                                  | {f"{s}.NS" for s in pf.symbols()})
            micro = {s for s, sl in active.items() if sl == "MICROCAP250"}
            sleeve_of.update(active)

        delisted: list[str] = []
        if delist_after_days is not None:
            # A holding with no bar for `delist_after_days` is gone (delisted,
            # suspended, merged away): close it at its last close less the
            # declared haircut, so its capital is not frozen forever.
            for s in pf.symbols():
                d = price_store.get(f"{s}.NS", as_of=friday)
                if d is None or (friday - d.index[-1].date()).days > delist_after_days:
                    last = float(d["close"].iloc[-1]) if d is not None else 0.0
                    px = max(0.0, last * (1 - delist_loss_pct / 100))
                    if s in pf.holdings:
                        log_trigger(s, last, friday, "delisted", False)
                    t = pf.sell(s, px, friday, reason="delisted", fill_price=px)
                    log_tranche(s, t, friday, False, delisted=True)
                    if t:
                        traded_value += t.value
                        delisted.append(s)
                        delisted_n += 1

        prices = price_store.get_many(week_tickers, as_of=friday)
        closes = {t[:-3]: float(df["close"].iloc[-1]) for t, df in prices.items()}

        exits: list[str] = []
        buys: list[strategy.RankedName] = []
        deferred: list[str] = []
        unfilled_buys: list[str] = []
        unfilled_exits: list[str] = []
        blocked_buys: list[str] = []
        entry_filtered: list[str] = []
        candidates = []

        trims: list[str] = []
        topups: list[str] = []
        red_exits: set[str] = set()
        if regime == strategy.RED and red_action == "half":
            # Research knob: halve each holding once per RED spell; the rest
            # stays, protected by its own stop.
            trims = [s for s in pf.symbols() if s not in trimmed]
        elif regime == strategy.RED and red_action == "exit_all":
            exits = pf.symbols()
            red_exits = set(exits)
        else:
            candidates = strategy.build_candidates(
                [(m.ticker, m.sector, m.symbol) for m in week_members], prices, compiled,
                ScannerFilters(as_of=friday),      # so stale prices are caught here too
            )
            if ranking is not None:
                candidates = _rerank_residual(candidates, weekly_closes, index_wk,
                                              friday, ranking)
            if selection == "random":
                # No-skill baseline: chance replaces the ranking, nothing else.
                # Exits at the strategy's measured rate; buys drawn from every
                # name the scan let through, then the same veto and caps.
                exits = [s for s in pf.symbols() if rng.random() < random_exit_pct / 100]
                keep = {s for s in pf.symbols() if s not in exits}
                pool = sorted(c.symbol for c in candidates
                              if c.rank is not None and c.symbol not in keep
                              and c.symbol not in exits)
                sector_by = {c.symbol: c.sector for c in candidates}
                drawn = rng.sample(pool, min(veto_rank_window, len(pool)))
                shortlist = [strategy.RankedName(s, i + 1, sector_by[s])
                             for i, s in enumerate(drawn)]
            else:
                held = [strategy.Position(s, sector_of.get(s, ""), sleeve_of.get(s, ""))
                        for s in pf.symbols()]
                audit = strategy.audit_holdings(held, candidates,
                                                rank_threshold=rank_exit_threshold)
                exits = [a.symbol for a in audit
                         if a.exit_flagged and a.symbol not in reentered]

                # Ranks 1..N only, minus what we already hold and what we're exiting.
                keep = {a.symbol for a in audit if a.symbol not in exits}
                if sell_queue:
                    # CAP1: a position still being sold (capacity-limited) keeps its
                    # slot and sector until it is gone; it is not "exited" again.
                    exits = [s for s in exits if s not in sell_queue]
                    keep |= {s for s in sell_queue if s in pf.holdings}
                shortlist = [
                    strategy.RankedName(c.symbol, c.rank, c.sector)
                    for c in candidates
                    if c.rank is not None and c.rank <= veto_rank_window
                    and c.symbol not in keep and c.symbol not in exits
                ]
            veto_now = apply_technical_veto and i >= rb_until
            if apply_technical_veto and not veto_now:
                rb_weeks_off += 1
            if veto_now:
                survivors = [r for r in strategy.evaluate_technical(
                                 shortlist, prices, **(technical_overrides or {}))
                             if not r.struck]
            else:
                survivors = shortlist     # research knob: every shortlisted name passes
            if min_high_proximity is not None:
                # Research filter: buy only names within X of their 52-week high.
                # Eliminate-only, like the veto ladder; holdings are not affected.
                survivors = [r for r in survivors
                             if _high_proximity(prices.get(f"{r.symbol}.NS"))
                             >= min_high_proximity]
            if smoothness is not None:
                survivors = [r for r in survivors
                             if _smooth_enough(prices.get(f"{r.symbol}.NS"), smoothness)]
            if sector_momentum is not None:
                strong = _strong_sectors(prices, sector_of, sector_momentum)
                survivors = [r for r in survivors if r.sector in strong]
            if relative_strength is not None:
                ic = index_daily["close"]
                ic = ic[ic.index.date <= friday]
                ic = pd.Series(ic.to_numpy(dtype=float),
                               index=ic.index.normalize().tz_localize(None)
                               if ic.index.tz is not None else ic.index.normalize())
                survivors = [r for r in survivors
                             if _rs_above_average(prices.get(f"{r.symbol}.NS"), ic,
                                                  int(relative_strength["window"]))]
            if fibonacci is not None:
                lo, hi = float(fibonacci["min"]), float(fibonacci["max"])
                w = int(fibonacci.get("window", 126))
                survivors = [r for r in survivors
                             if lo <= _fib_retracement(prices.get(f"{r.symbol}.NS"), w) <= hi]

            if fund_pit is not None:
                # Research filter: point-in-time quarterly results (announced
                # strictly before this Friday). Unknown passes; eliminate only.
                kept_s = []
                for r in survivors:
                    df = prices.get(f"{r.symbol}.NS")
                    px = float(df["close"].iloc[-1]) if df is not None and not df.empty else None
                    ok, known = fpit.passes(fund_pit.metrics(r.symbol, friday, px),
                                            fundamental_filter)
                    fund_checked += 1
                    fund_unknown += not known
                    if ok:
                        kept_s.append(r)
                    else:
                        fund_struck += 1
                        entry_filtered.append(r.symbol)
                survivors = kept_s

            if pledge_veto is not None:
                kept_pl = []
                for r in survivors:
                    seen_p = [v for d, v in pledges.get(r.symbol.split("_D")[0], []) if d < friday]
                    v = seen_p[-1] if seen_p else None
                    if v is None:
                        pledge_unknown += 1
                        kept_pl.append(r)
                        continue
                    pledge_known += 1
                    if v > p_max:
                        pledge_struck += 1
                        entry_filtered.append(r.symbol)
                    else:
                        kept_pl.append(r)
                survivors = kept_pl

            if pending_events:
                horizon = friday + dt.timedelta(days=window)
                kept_p = []
                for r in survivors:
                    if any(friday < d <= horizon for d, _ in pending_events.get(r.symbol, [])):
                        pending_struck += 1
                        entry_filtered.append(r.symbol)
                    else:
                        kept_p.append(r)
                survivors = kept_p

            remaining = [strategy.Position(s, sector_of.get(s, ""), sleeve_of.get(s, ""))
                         for s in keep]
            caps = strategy.apply_caps(
                [strategy.RankedName(s.symbol, s.rank, s.sector) for s in survivors],
                remaining, micro,
            )
            buys = caps.buys
            if regime == strategy.RED:
                # Research RED actions (freeze / losers / tighten): the usual
                # rank exits still run, but nothing new is bought in RED.
                buys = []
                if red_action == "losers":
                    red_exits = {s for s in pf.symbols() if s not in exits
                                 and closes.get(s) is not None
                                 and closes[s] < pf.holdings[s].entry_price}
                    exits = exits + sorted(red_exits)
                elif red_action == "tighten":
                    for s in pf.symbols():
                        if closes.get(s) is not None:
                            h = pf.holdings[s]   # ratchet: a stop is never lowered
                            h.stop_price = max(h.stop_price, closes[s] * (1 - red_tighten_pct / 100))

        # --- Monday open: execute -----------------------------------------
        monday = _next_session(index_days, friday)
        if monday is not None:
            full = {t: price_store.get(t, as_of=monday) for t in week_tickers}
            opens = {t[:-3]: _open_price(df, monday) for t, df in full.items()}

            alt_open = _open_price(price_store.get(alt_ticker, as_of=monday), monday)                 if alt_ticker else None

            for sym in trims:                                   # red_action='half'
                px = opens.get(sym)
                if px is not None:
                    t = pf.trim(sym, red_trim_pct / 100, px, monday, reason="regime_red_half")
                    if t:
                        traded_value += t.value
                    trimmed.add(sym)

            for sym in exits:                                   # sells first
                px = opens.get(sym)
                if px is not None:
                    if capacity is not None:
                        traded_value += sell_capped(
                            sym, px, monday, friday,
                            "regime_red" if sym in red_exits else "rank_exit")
                        continue
                    t = pf.sell(sym, px, monday,
                                reason="regime_red" if sym in red_exits else "rank_exit")
                    if t:
                        traded_value += t.value
                else:
                    unfilled_exits.append(sym)

            # The alt asset is a parking spot for RED weeks: park after the
            # equity sells settle, unpark before the GREEN buys need the cash.
            if regime == strategy.RED and alt_ticker and alt_open:
                target = pf.equity({**closes}) * alt_allocation_pct / 100
                held_alt = pf.alt.qty * alt_open if pf.alt else 0.0
                if target - held_alt > alt_open:
                    t = pf.buy_alt(alt_ticker, alt_open, target - held_alt, monday)
                    if t:
                        traded_value += t.value
            elif regime != strategy.RED and pf.alt is not None and alt_open:
                t = pf.sell_alt(alt_open, monday)
                if t:
                    traded_value += t.value

            if regime != strategy.RED:
                budget_each = pf.equity({**closes}) * position_weight_pct / 100
                # red_action='half': back to GREEN, restore halved holdings
                # that survived the audit to a full position first.
                for sym in sorted(trimmed):
                    px = opens.get(sym)
                    if sym in pf.holdings and sym not in exits and px:
                        need = budget_each - pf.holdings[sym].qty * px
                        if need > px and pf.cash > px:
                            t = pf.buy(sym, px, min(need, pf.cash), monday,
                                       stop_multiplier=stop_multiplier,
                                       sector=sector_of.get(sym, ""),
                                       sleeve=sleeve_of.get(sym, ""), reason="regime_green_topup")
                            if t:
                                traded_value += t.value
                                topups.append(sym)
                trimmed.clear()
                if capacity is not None and buys:
                    # CAP1: Friday's caps assumed this week's exits are gone. One that
                    # only part-filled is still held, so the buys are re-fitted to the
                    # ACTUAL Monday holdings: slots, sector cap and microcap cap all at
                    # once (a plain "drop the lowest-ranked buy" can still breach a
                    # sector or microcap cap).
                    held_now = [strategy.Position(s, sector_of.get(s, ""), sleeve_of.get(s, ""))
                                for s in pf.symbols()]
                    refit = strategy.apply_caps(
                        [strategy.RankedName(b.symbol, b.rank, b.sector) for b in buys],
                        held_now, micro)
                    allowed = {b.symbol for b in refit.buys}
                    dropped = [b.symbol for b in buys if b.symbol not in allowed]
                    if dropped:
                        cap_stats["buys_blocked_by_unfinished_exits"] += len(dropped)
                        blocked_buys.extend(dropped)
                        buys = [b for b in buys if b.symbol in allowed]
                for b in buys:
                    if unfilled_exits:
                        blocked_buys.append(b.symbol)
                        continue
                    px = opens.get(b.symbol)
                    if px is None:
                        unfilled_buys.append(b.symbol)
                        continue
                    if cpr is not None and not _cpr_allows(
                            prices.get(f"{b.symbol}.NS"), friday, px, cpr):
                        entry_filtered.append(b.symbol)    # slot stays empty this week
                        continue
                    # Not enough cash for a full position: defer it, exactly as
                    # the live Monday plan does — never open an undersized one.
                    if pf.cash < budget_each * bt_config.MIN_FILL_FRACTION:
                        deferred.append(b.symbol)
                        continue
                    alloc = min(budget_each, pf.cash)
                    if capacity is not None:
                        cap, day_tv = cap_value(b.symbol, monday, friday)
                        cap_stats["planned_buy_value"] += alloc
                        if cap < pf.costs.fill_price(px, "buy"):
                            cap_stats["skipped_buys"] += 1
                            cap_stats["lost_buy_value"] += alloc
                            entry_filtered.append(b.symbol)   # no capacity: slot stays empty
                            continue
                        # Every rupee the cap removes counts as lost (an order never
                        # exceeds its cap); "partial" counts orders cut by >= 1%.
                        cut = cap < 0.99 * alloc
                        cap_stats["lost_buy_value"] += max(0.0, alloc - cap)
                        alloc = min(alloc, cap)
                    t = pf.buy(b.symbol, px, alloc, monday,
                               stop_multiplier=stop_multiplier,
                               sector=sector_of.get(b.symbol, ""),
                               sleeve=sleeve_of.get(b.symbol, ""),
                               reason=f"rank_{b.rank}")
                    if capacity is not None and t:
                        note_order(t.value, day_tv)
                        if cut:
                            cap_stats["partial_buys"] += 1
                    if t:
                        traded_value += t.value
                        if reentry is not None:          # a ranked buy resets the anchor
                            anchor[b.symbol] = pf.holdings[b.symbol].entry_price
                            pending.pop(b.symbol, None)
                            reentered.discard(b.symbol)

                if contribution is not None and sip_pending:
                    sip_pending = False
                    mode = contribution.get("topup", "none")
                    band = float(contribution.get("band", 0.9))
                    rank_of = {c.symbol: c.rank for c in candidates if c.rank is not None}
                    order = sorted(pf.symbols(),
                                   key=lambda s: (rank_of.get(s) is None, rank_of.get(s, 0), s))
                    if mode == "reset":
                        for sym in order:
                            px = opens.get(sym)
                            if px is None:
                                continue
                            val = pf.holdings[sym].qty * px
                            if val > budget_each / band:
                                t = pf.trim(sym, (val - budget_each) / val, px, monday,
                                            reason="sip_trim")
                                if t:
                                    traded_value += t.value
                                    sip_trims += 1
                    if mode != "none":
                        for sym in order:
                            px = opens.get(sym)
                            if px is None or sym not in pf.holdings:
                                continue
                            if mode == "ranked" and not (
                                    sym in rank_of and rank_of[sym] <= int(contribution["rank_max"])):
                                continue
                            h = pf.holdings[sym]
                            need = budget_each - h.qty * px
                            if h.qty * px >= band * budget_each or need <= px or pf.cash <= px:
                                continue
                            old_stop = h.stop_price
                            t = pf.buy(sym, px, min(need, pf.cash), monday,
                                       stop_multiplier=stop_multiplier,
                                       sector=sector_of.get(sym, ""),
                                       sleeve=sleeve_of.get(sym, ""), reason="sip_topup")
                            if t:
                                traded_value += t.value
                                sip_topups += 1
                                h.stop_price = max(old_stop, h.stop_price)

        if capacity is not None:                 # CAP1: the book right after Monday's buys
            held_now = pf.symbols()
            cap_stats["max_positions_after_buys"] = max(cap_stats["max_positions_after_buys"],
                                                        len(held_now))
            if held_now:
                sc = Counter(canonical_sector(sector_of.get(s, "")) for s in held_now)
                cap_stats["max_sector_count"] = max(cap_stats["max_sector_count"], max(sc.values()))
                cap_stats["max_microcap_count"] = max(
                    cap_stats["max_microcap_count"], sum(1 for s in held_now if s in micro))

        # --- through the week: stops --------------------------------------
        next_friday = fridays[i + 1]
        reentries: list[str] = []
        if reentry is None:
            stop_hits = _apply_stops(pf, tickers, monday, next_friday, traded_value,
                                     renko=renko,
                                     cap_sell=(lambda s, r, d, why: sell_capped(s, r, d, friday, why))
                                     if capacity is not None else None,
                                     queue=sell_queue if capacity is not None else None)
            traded_value = stop_hits["traded_value"]
        else:
            # Day by day, so a name stopped on Tuesday can be re-bought on
            # Thursday and a Wednesday re-entry is stop-checked from Thursday.
            stop_hits = {"symbols": [], "traded_value": traded_value}
            n_trades_seen = _arm_reentries(pf, anchor, pending, reentered, n_trades_seen,
                                           bool(reentry.get("only_after_loss")))
            days = [d for d in index_days if monday is not None and monday <= d <= next_friday]
            max_wait = reentry.get("max_wait_weeks")
            for day in days:
                h = _apply_stops(pf, tickers, day, day, stop_hits["traded_value"], renko=renko,
                                 cap_sell=(lambda s, r, d, why: sell_capped(s, r, d, friday, why))
                                 if capacity is not None else None,
                                 queue=sell_queue if capacity is not None else None)
                stop_hits["symbols"] += h["symbols"]
                stop_hits["traded_value"] = h["traded_value"]
                n_trades_seen = _arm_reentries(pf, anchor, pending, reentered, n_trades_seen,
                                           bool(reentry.get("only_after_loss")))
                if regime == strategy.RED:
                    continue                          # no buys of any kind in RED
                for sym in sorted(pending):
                    price, side, since = pending[sym]
                    if max_wait is not None and (day - since).days > 7 * int(max_wait):
                        del pending[sym]
                        continue
                    if day <= since or sym in pf.holdings:
                        continue
                    df = price_store.get(f"{sym}.NS", as_of=day)
                    if df is None or df.empty or df.index[-1].date() != day:
                        continue
                    row = df.iloc[-1]
                    o, hi, lo = float(row["open"]), float(row["high"]), float(row["low"])
                    if side == "up" and hi >= price:
                        ref = max(o, price)          # buy-stop: a gap up fills at the open
                    elif side == "down" and lo <= price:
                        ref = min(o, price)          # limit: a gap down fills at the open
                    else:
                        continue
                    held = [strategy.Position(s, sector_of.get(s, ""), sleeve_of.get(s, ""))
                            for s in pf.symbols()]
                    fit = strategy.apply_caps(
                        [strategy.RankedName(sym, 1, sector_of.get(sym, ""))], held, micro)
                    if not fit.buys:
                        continue                      # no slot / sector or microcap cap
                    budget = pf.equity({**closes}) * position_weight_pct / 100
                    if pf.cash < budget * bt_config.MIN_FILL_FRACTION:
                        continue
                    t = pf.buy(sym, ref, min(budget, pf.cash), day,
                               stop_multiplier=stop_multiplier,
                               sector=sector_of.get(sym, ""), sleeve=sleeve_of.get(sym, ""),
                               reason="reentry")
                    if t:
                        stop_hits["traded_value"] += t.value
                        pending.pop(sym, None)
                        reentered.add(sym)
                        reentries.append(sym)
                n_trades_seen = len(pf.trades)
            traded_value = stop_hits["traded_value"]

        # --- mark to market at the next Friday close ----------------------
        mark_date = next_friday

        # --- interest on idle cash (the liquid-fund parking of Spec v2.3) --
        if tiers is not None and pf.cash > 0:
            left, lo, taxed_int, free_int = pf.cash, 0.0, 0.0, 0.0
            for upto, wy, taxed in tiers:
                part = left if upto is None else min(left, upto - lo)
                if taxed:
                    taxed_int += part * wy
                else:
                    free_int += part * wy
                left -= part
                if upto is not None:
                    lo = upto
                if left <= 0:
                    break
            pf.cash += taxed_int + free_int
            cash_tier_free += free_int
            if pf.tax is not None and taxed_int:
                pf.cash -= pf.tax.cash_income(mark_date, taxed_int)
        elif weekly_cash_yield and pf.cash > 0:
            interest = pf.cash * weekly_cash_yield
            pf.cash += interest
            if pf.tax is not None:
                pf.cash -= pf.tax.cash_income(mark_date, interest)

        # --- DIV1: dividends with ex-dates in this week, then due payments ---
        week_syms = set(pf.holdings) | {t.symbol for t in pf.trades[div_trade_mark:]}
        while div_next < len(div_events) and div_events[div_next][0] <= mark_date:
            exd, sym, per_share, rec = div_events[div_next]
            div_next += 1
            if exd <= friday or sym not in week_syms:
                continue                        # before the first week, or not held
            # Shares held at the close of the session before the ex-date: every
            # trade dated before the ex-date (a sale on the ex-date keeps it).
            qty = sum((t.qty if t.side == "buy" else -t.qty)
                      for t in pf.trades if t.symbol == sym and t.date < exd)
            if qty <= 0:
                continue
            gross = qty * per_share
            tax = pf.tax.cash_income(exd, gross) if pf.tax is not None else 0.0
            net = gross - tax
            pay = exd + dt.timedelta(days=int(dividends.get("delay_days", 30)))
            div_receivables.append((pay, net))
            pf.receivable += net
            div_stats["credited"] += 1
            div_stats["gross"] += gross
            div_stats["tax"] += tax
            div_stats["net"] += net
            div_stats["audit"].append({"symbol": sym, "record_date": rec, "ex_date": exd.isoformat(),
                                       "per_adj_share": per_share, "qty": qty,
                                       "gross": round(gross, 2), "tax": round(tax, 2),
                                       "net": round(net, 2), "pay_date": pay.isoformat()})
        due = [x for x in div_receivables if x[0] <= mark_date]
        if due:
            div_receivables = [x for x in div_receivables if x[0] > mark_date]
            paid = sum(v for _, v in due)
            pf.receivable -= paid
            pf.cash += paid
            div_stats["paid"] += paid

        mark_prices = {
            t[:-3]: float(df["close"].iloc[-1])
            for t, df in price_store.get_many(
                tickers if schedule is None else [f"{s}.NS" for s in pf.symbols()],
                as_of=mark_date).items()
        }
        if alt_ticker:                       # value the parking asset as well
            alt_df = price_store.get(alt_ticker, as_of=mark_date)
            if alt_df is not None and not alt_df.empty:
                mark_prices[alt_ticker] = float(alt_df["close"].iloc[-1])
        eq = pf.equity(mark_prices)
        if contribution is not None and eq > 0:
            sip_cash_frac.append(pf.cash / eq)
        equity_rows.append({"date": mark_date.isoformat(), "equity": round(eq, 2),
                            "cash": round(pf.cash, 2), "positions": len(pf.holdings),
                            "regime": regime,
                            "alt_value": round(pf.alt.qty * mark_prices.get(alt_ticker, 0.0), 2)
                            if pf.alt and alt_ticker else 0.0})
        exposure.append(bool(pf.holdings))
        weekly_log.append({
            "week_end": friday.isoformat(), "regime": regime,
            "line_label": line_label, "line_value": line_value,
            "exits": exits, "buys": [b.symbol for b in buys],
            "deferred": deferred,                 # selected, but not enough cash
            "unfilled_buys": unfilled_buys, "unfilled_exits": unfilled_exits,
            "blocked_buys": blocked_buys,
            "entry_filtered": entry_filtered,
            "reentries": reentries,
            "stops_hit": stop_hits["symbols"],
            "delisted": delisted,
            "held": pf.symbols(), "equity": round(eq, 2),
            "eligible": sum(1 for c in candidates if c.eligible),
        })

    out = _assemble(
        pf, equity_rows, weekly_log, exposure, traded_value,
        bench_opt=bench_opt, bench_window=bench_weekly,
        mark_prices=mark_prices, mark_date=mark_date,
        fridays=fridays, starting_capital=starting_capital,
        universe_id=universe_id, index_opt=index_opt, filt=filt, formula=formula,
        alt_opt=alt_opt, alt_allocation_pct=alt_allocation_pct, clipped=clipped,
        cash_yield_pct=cash_yield_pct, apply_technical_veto=apply_technical_veto,
        selection=selection, random_seed=random_seed, random_exit_pct=random_exit_pct,
        min_high_proximity=min_high_proximity, smoothness=smoothness, ranking=ranking,
        sector_momentum=sector_momentum, relative_strength=relative_strength,
        renko=renko, cpr=cpr, fibonacci=fibonacci, reentry=reentry,
        fundamental_filter=fundamental_filter,
        fund_counts=(fund_checked, fund_struck, fund_unknown),
        technical_overrides=technical_overrides, red_action=red_action,
        red_tighten_pct=red_tighten_pct, red_trim_pct=red_trim_pct, requested_start=start,
        position_weight_pct=position_weight_pct, stop_multiplier=stop_multiplier,
        cost_bps=cost_bps, slippage_bps=slippage_bps, members=members,
    )
    out["config"]["point_in_time_universe"] = schedule is not None
    out["config"]["delist_after_days"] = delist_after_days
    out["config"]["delist_loss_pct"] = delist_loss_pct
    out["config"]["delisted_exits"] = delisted_n
    out["config"]["shared_unknown_sector"] = shared_unknown_sector
    out["config"]["pending_action_veto"] = pending_action_veto
    out["config"]["pending_action_struck"] = pending_struck
    out["config"]["pledge_veto"] = pledge_veto
    out["config"]["cash_tiers"] = cash_tiers
    out["config"]["cash_tax_free_income"] = round(cash_tier_free, 2)
    out["config"]["rebound_mode"] = rebound_mode
    out["config"]["rebound_triggers"] = rb_triggers
    out["config"]["rebound_weeks_veto_off"] = rb_weeks_off
    if dividends is not None:
        out["config"]["dividends"] = {
            **dividends, "credited": div_stats["credited"],
            "gross": round(div_stats["gross"], 2), "tax": round(div_stats["tax"], 2),
            "net": round(div_stats["net"], 2), "paid": round(div_stats["paid"], 2),
            "receivable_at_end": round(pf.receivable, 2), "audit": div_stats["audit"]}
    if capacity is not None:
        planned = cap_stats["planned_buy_value"]
        ss = cap_stats["sell_sessions"]
        out["config"]["capacity"] = {
            **capacity,
            "planned_buy_value": round(planned, 2),
            # Value lost to the cap only (cut orders + skipped ones), not share rounding.
            "lost_buy_value": round(cap_stats["lost_buy_value"], 2),
            "unfilled_buy_pct": round(cap_stats["lost_buy_value"] / planned * 100, 2)
            if planned else 0.0,
            "partial_buys": cap_stats["partial_buys"], "skipped_buys": cap_stats["skipped_buys"],
            "capped_sells": cap_stats["capped_sells"],
            "avg_sell_sessions": round(sum(ss) / len(ss), 2) if ss else 0.0,
            "max_sell_sessions": max(ss) if ss else 0,
            "still_selling_at_end": sorted(sell_queue),
            # Diagnostic (CAP1 slow-sales check): every sale that took more than 5
            # sessions, plus the ones still open at the end.
            "slow_sells": cap_stats["slow_sells"] + [
                _slow_sell(s, e, e["last"], done=False) for s, e in sorted(sell_queue.items())],
            # CAP2: finished queued sales by tag, counted in unlocked selling sessions.
            "lock_sales": len(cap_stats["lock_sales"]),
            "thin_sales": len(cap_stats["thin_sales"]),
            "max_unlocked_sessions_lock": max(cap_stats["lock_sales"], default=0),
            "max_unlocked_sessions_thin": max(cap_stats["thin_sales"], default=0),
            **({"exit_log": exit_log + [_exit_record(e, end, done=False)
                                        for _, e in sorted(exit_open.items())]}
               if capacity.get("exit_log") else {}),
            "max_order_pct_of_day_value": round(cap_stats["max_order_pct_of_day_value"], 2),
            "buys_blocked_by_unfinished_exits": cap_stats["buys_blocked_by_unfinished_exits"],
            "max_positions": max(r["positions"] for r in equity_rows),          # Friday marks
            "max_positions_after_buys": cap_stats["max_positions_after_buys"],  # Monday books
            "max_sector_count": cap_stats["max_sector_count"],
            "max_microcap_count": cap_stats["max_microcap_count"],
        }
        out["limitations"] = out.get("limitations", []) + [
            f"CAPACITY ({capacity}): each order is limited to {capacity['participation_pct']}% of "
            "the lower of that day's traded value and the prior median; unfilled buys are "
            "dropped" + ("; large sells are spread over following sessions" if capacity.get(
                "sells", True) else "") + ". Delisted holdings still exit in full. A research "
            "rule, not part of the live strategy."]
    if contribution is not None:
        _sip_block(out, pf, equity_rows, sip_units, sip_flows, exposure, contribution,
                   starting_capital=starting_capital, start=fridays[0],
                   mark_prices=mark_prices, mark_date=mark_date, bench_weekly=bench_weekly,
                   topups=sip_topups, trims=sip_trims, cash_frac=sip_cash_frac)
    out["config"]["pledge_checks"] = {"struck": pledge_struck, "known": pledge_known,
                                      "unknown": pledge_unknown}
    if schedule is not None:
        out["limitations"] = [c for c in out.get("limitations", [])
                          if not c.startswith("Fixed universe")] + [
            "Point-in-time universe: each week trades only that period's members "
            "(delisted names included), so survivorship bias is removed."]
    return out


def _sip_block(out, pf, equity_rows, units, flows, exposure, contribution, *,
               starting_capital, start, mark_prices, mark_date, bench_weekly,
               topups, trims, cash_frac) -> None:
    """Contribution runs: rupee equity mixes deposits with returns, so the
    headline metrics are recomputed on a unit NAV (time-weighted, comparable to
    a no-deposit run) and the money-weighted return (XIRR) is reported, before
    and after the exit tax on what is still held. The benchmark gets the same
    deposits on the same dates, with its own exit tax."""
    # NAV per row: units change only at deposits, which land after a row is marked.
    dep = {d.isoformat(): a for d, a in flows}
    nav_vals, u = [], 1.0
    for r in equity_rows:
        nav = r["equity"] / u
        r["nav"] = round(nav, 4)
        nav_vals.append(nav)
        a = dep.get(r["date"])
        if a:
            u += a / nav
    curve = pd.Series(nav_vals, index=pd.to_datetime([r["date"] for r in equity_rows]))
    out["metrics"] = metrics_mod.compute(curve, exposure).as_dict()

    end_eq = float(equity_rows[-1]["equity"])
    exit_tax = pf.liquidation_tax(mark_prices, mark_date)
    cash_flows = [(start, -starting_capital)] + [(d, -a) for d, a in flows]
    invested = starting_capital + sum(a for _, a in flows)
    rupees = pd.Series([r["equity"] for r in equity_rows])

    bw = bench_weekly.copy()
    bw.index = pd.to_datetime(bw.index)
    lots, b_units = [], 0.0
    for d, a in [(start, starting_capital)] + flows:
        px = bw.asof(pd.Timestamp(d))
        px = float(bw.iloc[0] if pd.isna(px) else px)
        lots.append((d, a, a / px))
    b_last = float(bw.iloc[-1])
    b_end = sum(q for _, _, q in lots) * b_last
    ledger = tax_mod.TaxLedger()
    b_tax = sum(ledger.realise(mark_date, q * b_last - a, (mark_date - d).days)
                for d, a, q in lots)

    out["config"]["contribution"] = {
        **contribution,
        "deposits": len(flows), "invested": round(invested, 2),
        "end_equity": round(end_eq, 2), "exit_tax": round(exit_tax, 2),
        "end_after_exit": round(end_eq - exit_tax, 2),
        "xirr_pct": round(metrics_mod.xirr_pct(cash_flows + [(mark_date, end_eq)]), 2),
        "xirr_after_exit_pct": round(
            metrics_mod.xirr_pct(cash_flows + [(mark_date, end_eq - exit_tax)]), 2),
        "rupee_max_drawdown_pct": round(float((rupees / rupees.cummax() - 1).min()) * 100, 2),
        "avg_cash_pct": round(100 * sum(cash_frac) / len(cash_frac), 2) if cash_frac else 0.0,
        "topup_buys": topups, "reset_trims": trims,
        "benchmark": {
            "end_value": round(b_end, 2), "exit_tax": round(b_tax, 2),
            "xirr_pct": round(metrics_mod.xirr_pct(cash_flows + [(mark_date, b_end)]), 2),
            "xirr_after_exit_pct": round(
                metrics_mod.xirr_pct(cash_flows + [(mark_date, b_end - b_tax)]), 2),
        },
    }
    if isinstance(out.get("tax"), dict) and out["tax"].get("enabled"):
        for side in ("strategy", "benchmark"):
            out["tax"][side]["cagr_after_exit_pct"] = None   # see contribution XIRR
    out["limitations"] = out.get("limitations", []) + [
        f"MONTHLY CONTRIBUTION ({contribution}): Rs {float(contribution['amount']):,.0f} is "
        "added on the first Friday of each month. Headline metrics use a unit NAV "
        "(time-weighted); see config.contribution for XIRR. A top-up merges into the "
        "holding, so its tax holding period is counted from the first buy. A research "
        "rule, not part of the live strategy."]


RENKO_KINDS = {"pct", "atr"}
RED_ACTIONS = {"exit_all", "half", "freeze", "losers", "tighten"}
TECHNICAL_KNOBS = {"trend_period", "extension_period", "rsi_period",
                   "max_extension_pct", "max_rsi"}


def _arm_reentries(pf: Portfolio, anchor: dict, pending: dict, reentered: set,
                   seen: int, only_after_loss: bool = False) -> int:
    """reentry knob: every sell since trade `seen` of a name with an anchor puts
    it on the waiting list — wait to rise to the anchor if it was sold below
    it, to fall back to it if sold above. With `only_after_loss`, a sale that
    made money (net of charges) arms nothing. Returns the new trade count."""
    for t in pf.trades[seen:]:
        if t.side == "sell" and t.symbol in anchor and t.symbol not in pf.holdings:
            reentered.discard(t.symbol)
            if only_after_loss and (t.pnl or 0.0) >= 0:
                continue
            p = anchor[t.symbol]
            pending[t.symbol] = (p, "up" if t.price < p else "down", t.date)
    return len(pf.trades)


def _atr(df: pd.DataFrame, before: dt.date, n: int = 14) -> float:
    """Mean true range of the `n` sessions strictly before `before`."""
    d = df[df.index.date < before]
    if len(d) < n + 1:
        return float("nan")
    h, l, c = (d[k].to_numpy(dtype=float) for k in ("high", "low", "close"))
    tr = np.maximum(h[1:] - l[1:], np.maximum(abs(h[1:] - c[:-1]), abs(l[1:] - c[:-1])))
    return float(tr[-n:].mean())


class _Renko:
    """Close-based Renko on one holding, anchored at the entry fill.

    Up-bricks are added while the close clears the next brick; the exit fires
    on a close `reversal` bricks below the top brick. pct: bricks are a fixed
    percentage (multiplicative). atr: bricks are a fixed amount, `atr_mult` x
    the 14-day ATR measured before entry.
    """

    def __init__(self, rule: dict, base: float, atr: float):
        self.kind, self.rev = rule["kind"], int(rule.get("reversal", 2))
        self.top = base
        self.b = float(rule["brick_pct"]) / 100 if self.kind == "pct" \
            else float(rule.get("atr_mult", 1.0)) * atr

    def exit_on(self, close: float) -> bool:
        if self.kind == "pct":
            while close >= self.top * (1 + self.b):
                self.top *= 1 + self.b
            return close <= self.top * (1 - self.b) ** self.rev
        while close >= self.top + self.b:
            self.top += self.b
        return close <= self.top - self.rev * self.b


def _apply_stops(pf: Portfolio, tickers: list[str], start: dt.date | None,
                 end: dt.date | None, traded_value: float,
                 renko: dict | None = None, cap_sell=None, queue: dict | None = None) -> dict:
    """Close any position whose daily LOW pierced its stop during the week.

    Fill = min(stop, that day's open), less configured slippage.
    With a research `renko` rule, a Renko reversal on a day's CLOSE also exits,
    filled at that close less slippage (the hard stop is checked first each day).
    """
    hits: list[str] = []
    if start is None or end is None:
        return {"symbols": hits, "traded_value": traded_value}

    def drain_queue(value: float) -> float:
        """Capacity research (CAP1): positions being sold continue, one capped
        tranche per session at that day's open, after the day last sold."""
        for sym in list(queue or {}):
            df = price_store.get(f"{sym}.NS", as_of=end)
            if sym not in pf.holdings or df is None:
                queue.pop(sym, None)
                continue
            window = df[(df.index.date >= start) & (df.index.date <= end)]
            for ts, row in window.iterrows():
                if ts.date() <= queue[sym]["last"]:
                    continue
                day_open = float(row["open"])
                if not math.isfinite(day_open) or day_open <= 0:
                    continue
                value += cap_sell(sym, day_open, ts.date(), queue[sym]["reason"])
                if sym not in pf.holdings:
                    break
        return value

    traded_value = drain_queue(traded_value)          # sales carried over from earlier days

    for sym in pf.symbols():
        if queue is not None and sym in queue:
            continue
        h = pf.holdings[sym]
        df = price_store.get(f"{sym}.NS", as_of=end)
        if df is None:
            continue
        bricks = None
        if renko is not None:
            atr = _atr(df, h.entry_date) if renko["kind"] == "atr" else 0.0
            if np.isfinite(atr) and atr >= 0:
                bricks = _Renko(renko, h.entry_price, atr)
            if bricks is not None and not bricks.b > 0:
                bricks = None                  # a zero brick would never move
            if bricks is not None:
                # Replay the closes already seen since entry, so the top brick
                # is where it was at the start of this week. (Fixed 19 Dec 2026:
                # this replay was nested under the zero-brick branch, so valid
                # bricks restarted from the entry price every week.)
                for c in df["close"][(df.index.date >= h.entry_date)
                                     & (df.index.date < start)].to_numpy(dtype=float):
                    bricks.exit_on(c)
        window = df[(df.index.date >= start) & (df.index.date <= end)]
        for ts, row in window.iterrows():
            if bricks is not None and ts.date() >= h.entry_date:
                close = float(row["close"])
                renko_hit = math.isfinite(close) and bricks.exit_on(close)
            else:
                renko_hit = False
            if float(row["low"]) > h.stop_price and renko_hit:
                fill = pf.costs.fill_price(close, "sell")
                t = pf.sell(sym, fill, ts.date(), reason="renko_exit", fill_price=fill)
                if t:
                    traded_value += t.value
                    hits.append(sym)
                break
            if float(row["low"]) <= h.stop_price:
                day_open = float(row["open"])
                if not math.isfinite(day_open) or day_open <= 0:
                    raise BacktestError(
                        f"Cannot price stop for {sym} on {ts.date()}: invalid open.")
                fill = min(h.stop_price, day_open)
                if cap_sell is not None:
                    traded_value += cap_sell(sym, fill, ts.date(), "stop_hit")
                    hits.append(sym)
                    break
                fill = pf.costs.fill_price(fill, "sell")
                t = pf.sell(sym, fill, ts.date(), reason="stop_hit", fill_price=fill)
                if t:
                    traded_value += t.value
                    hits.append(sym)
                break
    if queue:
        traded_value = drain_queue(traded_value)      # stops that only part-filled this week
    return {"symbols": hits, "traded_value": traded_value}


def _tax_block(pf: Portfolio, curve: pd.Series, bench_curve: pd.Series,
               mark_prices: dict[str, float], mark_date: dt.date) -> dict:
    """After-tax comparison on equal terms: both sides sold on the last day.

    The strategy's curve is already net of tax on everything it SOLD, but its
    open positions still carry untaxed gains; the benchmark has paid nothing at
    all. Charging each its exit tax is the only like-for-like end figure.
    """
    if pf.tax is None:
        return {"enabled": False}

    def side(start: float, end: float, exit_tax: float, periods: int) -> dict:
        after = end - exit_tax
        return {"exit_tax": round(exit_tax, 2),
                "end_equity_after_exit": round(after, 2),
                "cagr_after_exit_pct": round(metrics_mod.cagr_pct(start, after, periods), 2)}

    rules = pf.tax.rules
    s_start, s_end = float(curve.iloc[0]), float(curve.iloc[-1])
    b_start, b_end = float(bench_curve.iloc[0]), float(bench_curve.iloc[-1])
    held_days = (bench_curve.index[-1] - bench_curve.index[0]).days
    return {
        "enabled": True,
        **pf.tax.summary(),
        "strategy": side(s_start, s_end, pf.liquidation_tax(mark_prices, mark_date),
                         len(curve) - 1),
        "benchmark": side(b_start, b_end,
                          tax_mod.exit_tax(b_end - b_start, held_days, rules),
                          len(bench_curve) - 1),
    }


def _assemble(pf, equity_rows, weekly_log, exposure, traded_value, *, bench_opt,
              bench_window, mark_prices, mark_date,
              fridays, starting_capital, universe_id, index_opt, filt, formula,
              position_weight_pct, stop_multiplier, cost_bps, slippage_bps, members,
              alt_opt=None, alt_allocation_pct=100.0, clipped=None,
              requested_start=None, cash_yield_pct=0.0,
              apply_technical_veto=True, selection="rank", random_seed=0,
              random_exit_pct=0.0, min_high_proximity=None, smoothness=None,
              ranking=None, sector_momentum=None, relative_strength=None,
              renko=None, cpr=None, fibonacci=None, reentry=None, fundamental_filter=None,
              fund_counts=(0, 0, 0), technical_overrides=None,
              red_action="exit_all", red_tighten_pct=10.0,
              red_trim_pct=50.0) -> dict:
    curve = pd.Series(
        [r["equity"] for r in equity_rows],
        index=pd.to_datetime([r["date"] for r in equity_rows]),
    )
    m = metrics_mod.compute(curve, exposure)

    bench_weekly = bench_window
    bench_curve = metrics_mod.buy_and_hold(bench_weekly, starting_capital)
    bench = metrics_mod.compute(bench_curve)
    bench_start = bench_weekly.index[0].date()
    tax_block = _tax_block(pf, curve, bench_curve, mark_prices, mark_date)

    mean_equity = float(curve.mean()) if len(curve) else 0.0
    return {
        "config": {
            "universe_id": universe_id, "universe_size": len(members),
            "index_id": index_opt.id, "index_label": index_opt.label,
            "index_ticker": index_opt.ticker,
            "filter_id": filt.id, "filter_label": filt.label,
            "formula": formula,
            "start": fridays[0].isoformat(), "end": fridays[-1].isoformat(),
            "requested_start": requested_start.isoformat() if requested_start else None,
            "start_clipped": bool(clipped),
            "starting_capital": starting_capital,
            "position_weight_pct": position_weight_pct,
            "stop_multiplier": stop_multiplier,
            "cost_bps": cost_bps, "slippage_bps": slippage_bps,
            "alt_asset_id": alt_opt.id if alt_opt else None,
            "alt_asset_label": alt_opt.label if alt_opt else "",
            "alt_allocation_pct": alt_allocation_pct if alt_opt else 0.0,
            "cash_yield_pct": cash_yield_pct,
            "benchmark_id": bench_opt.id, "benchmark_label": bench_opt.label,
            "benchmark_total_return": bench_opt.total_return,
            "benchmark_start": bench_start.isoformat(),
            "benchmark_end": bench_weekly.index[-1].date().isoformat(),
            "apply_tax": pf.tax is not None,
            "apply_technical_veto": apply_technical_veto,
            "selection": selection,
            "min_high_proximity": min_high_proximity,
            "smoothness": smoothness,
            "ranking": ranking,
            "sector_momentum": sector_momentum,
            "relative_strength": relative_strength,
            "renko": renko,
            "cpr": cpr,
            "fibonacci": fibonacci,
            "reentry": reentry,
            "fundamental_filter": fundamental_filter,
            "fundamental_checks": dict(zip(("checked", "struck", "unknown"), fund_counts))
            if fundamental_filter is not None else None,
            "technical_overrides": technical_overrides,
            "red_action": red_action,
            **({"red_tighten_pct": red_tighten_pct} if red_action == "tighten" else {}),
            **({"red_trim_pct": red_trim_pct} if red_action == "half" else {}),
            **({"random_seed": random_seed, "random_exit_pct": random_exit_pct}
               if selection == "random" else {}),
        },
        "metrics": m.as_dict(),
        "benchmark": bench.as_dict(),
        "tax": tax_block,
        "trade_stats": metrics_mod.trade_stats(pf.trades),
        "turnover": metrics_mod.turnover(traded_value, mean_equity, len(equity_rows)),
        "equity_curve": equity_rows,
        "benchmark_curve": [
            {"date": d.date().isoformat(), "equity": round(float(v), 2)}
            for d, v in bench_curve.items()
        ],
        "weeks": weekly_log,
        "trades": [
            {"date": t.date.isoformat(), "symbol": t.symbol, "side": t.side, "qty": t.qty,
             "price": t.price, "value": t.value, "charges": t.charges, "reason": t.reason,
             "pnl": t.pnl, "tax": t.tax}
            for t in pf.trades
        ],
        "limitations": ([clipped] if clipped else []) + ([
            "The technical veto (50-DMA, 20-DMA extension, RSI) is switched OFF for this "
            "run, so it does not test the live rules: every shortlisted name may be bought."
        ] if not apply_technical_veto else []) + ([
            f"RANDOM PICKS (seed {random_seed}): buys are drawn at random from the names "
            f"the scan let through and holdings exit with a {random_exit_pct:g}% weekly "
            "chance instead of on rank. A no-skill baseline, not the strategy."
        ] if selection == "random" else []) + ([
            f"52-WEEK-HIGH FILTER: new buys must close within "
            f"{(1 - min_high_proximity) * 100:g}% of their 52-week high. A research rule, "
            "not part of the live strategy."
        ] if min_high_proximity is not None else []) + ([
            f"SMOOTHNESS FILTER ({smoothness}): new buys must pass a trend-smoothness "
            "test. A research rule, not part of the live strategy."
        ] if smoothness is not None else []) + ([
            f"RESIDUAL-MOMENTUM RANKING ({ranking}): the formula ranking is replaced. "
            "A research rule, not part of the live strategy."
        ] if ranking is not None else []) + ([
            f"SECTOR-MOMENTUM FILTER ({sector_momentum}): new buys must come from the "
            "strongest sectors by median member return. A research rule, not part of the "
            "live strategy."
        ] if sector_momentum is not None else []) + ([
            f"RELATIVE-STRENGTH FILTER ({relative_strength}): new buys must have a "
            "stock/index ratio above its own average. A research rule, not part of the "
            "live strategy."
        ] if relative_strength is not None else []) + ([
            f"RENKO EXIT ({renko}): holdings also exit on a Renko reversal of the daily "
            "close, filled at that close less slippage. A research rule, not part of the "
            "live strategy."
        ] if renko is not None else []) + ([
            f"CPR ENTRY FILTER ({cpr}): a selected buy is skipped unless Monday's open "
            "clears the weekly Central Pivot Range; its slot stays empty that week. A "
            "research rule, not part of the live strategy."
        ] if cpr is not None else []) + ([
            f"FIBONACCI ENTRY FILTER ({fibonacci}): new buys must sit inside the given "
            "retracement band of their latest 6-month swing. A research rule, not part of "
            "the live strategy."
        ] if fibonacci is not None else []) + ([
            f"RE-ENTRY AT ORIGINAL PRICE ({reentry}): after any exit, a name is re-bought "
            "the day its price returns to the entry fill of its last ranked buy (GREEN "
            "weeks only, spare slots and the usual caps); a re-entry has no rank exit, only "
            "the 20% stop and the RED exit. A research rule, not part of the live strategy."
        ] if reentry is not None else []) + ([
            f"FUNDAMENTAL FILTER ({fundamental_filter}): buys must pass point-in-time quarterly "
            "results from NSE XBRL filings (announced before the decision Friday; data from "
            "mid-2018). Unknown values pass. A research rule, not part of the live strategy."
        ] if fundamental_filter is not None else []) + ([
            f"TECHNICAL VETO LOOSENED ({technical_overrides}): the live veto thresholds "
            "are overridden. A research rule, not part of the live strategy."
        ] if technical_overrides else []) + ([
            {"half": f"PARTIAL EXIT ON RED: a RED week sells {red_trim_pct:g}% of each holding "
                     "instead of all of it; cut holdings are topped back up when GREEN returns.",
             "freeze": "FREEZE ON RED: a RED week buys nothing but sells nothing for the "
                       "regime; holdings keep their stop and rank exit.",
             "losers": "SELL LOSERS ON RED: a RED week sells only holdings below their entry "
                       "price; the rest keep their stop and rank exit; nothing is bought.",
             "tighten": f"TIGHTEN STOPS ON RED: a RED week raises each stop to {red_tighten_pct:g}% "
                        "below that Friday's close (never lowers it); nothing is sold for the regime or "
                        "bought.",
             }[red_action] + " A research rule, not part of the live strategy."
        ] if red_action != "exit_all" else []) + [
            "Fixed universe (today's index membership applied to all history) — "
            "survivorship bias flatters these results.",
            "The fundamental veto (pledging, interest coverage, pending actions) is not "
            "simulated: those values are not available historically. Per the Rulebook's "
            "data-safeguard, unverifiable checks pass.",
            "Stop fills use min(stop, day's open) less configured slippage, including the "
            "execution day. Daily bars cannot establish when a stop was placed or whether "
            "an order filled; gaps, halts and market impact can make actual fills worse.",
            "Missing execution opens leave orders unfilled; missing or stale prices can "
            "also make marked portfolio values unreliable.",
            "When an exit has no execution open, that week's planned buys are blocked "
            "because the portfolio still contains the unsold position.",
            "Prices are yfinance adjusted closes, which differ slightly from NSE prints.",
            "Vendor-tick repairs may use surrounding observations, including later prices.",
            "The benchmark is an index or proxy, not a model of actual fund expenses "
            "and tracking differences.",
        ] + ([
            "Tax is modelled at TODAY'S rates for the whole history (short-term 20%, "
            "long-term 12.5% above Rs 1.25 lakh a year, parked-cash income at 30%) and paid "
            "as gains are realised. Surcharge and cess are not included, so the real bill "
            "is slightly higher.",
        ] if pf.tax is not None else [
            "Tax is NOT modelled in this run. The strategy turns over about six times a "
            "year, so nearly every gain is short-term — pre-tax returns overstate what "
            "you would keep.",
        ]) + ([] if bench_opt.total_return else [
            f"The benchmark {bench_opt.label} is a PRICE index: it leaves out dividends "
            "(roughly 1% a year), so the strategy's lead over it is overstated by about "
            "that much. Use a total-return benchmark for a fair comparison.",
        ]) + ([
            f"Idle cash is credited a fixed {cash_yield_pct:g}% a year, standing in for a "
            "liquid or overnight fund. Real yields moved between roughly 3% and 9% over "
            "this period.",
        ] if cash_yield_pct else []) + ([
            f"RED weeks park {alt_allocation_pct:g}% of equity in {alt_opt.label}. "
            f"That series starts {alt_opt.first_session or 'later than the test'} — earlier "
            "RED weeks simply stay in cash, so the benefit only applies to part of the run.",
        ] if alt_opt else []),
    }
