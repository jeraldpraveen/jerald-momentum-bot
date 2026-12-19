"""Edge behaviour of the backtest building blocks that the main suites never
reach: a wiped-out account, a trim too small for one share, and price files
that arrive unsorted or timezone-stamped."""

import datetime as dt

import numpy as np
import pandas as pd

from app.backtest import metrics, price_store
from app.backtest.portfolio import Portfolio
from tests.unit.test_backtest_data import bt_dirs  # noqa: F401


def test_xirr_of_an_account_worth_nothing_is_minus_100():
    d0 = dt.date(2020, 1, 1)
    assert metrics.xirr_pct([]) == -100.0
    assert metrics.xirr_pct([(d0, -100.0), (dt.date(2021, 1, 1), 0.0)]) == -100.0


def test_a_trim_too_small_for_one_share_sells_nothing():
    pf = Portfolio(cash=10_000.0)
    pf.buy("AAA", 100.0, 1_000.0, dt.date(2024, 1, 1), stop_multiplier=0.8)
    qty = pf.holdings["AAA"].qty
    trades = len(pf.trades)
    assert pf.trim("AAA", 0.5 / qty, 100.0, dt.date(2024, 1, 2)) is None   # < 1 share
    assert pf.holdings["AAA"].qty == qty and len(pf.trades) == trades


def _frame(dates, closes, tz=None):
    idx = pd.DatetimeIndex(pd.to_datetime(dates))
    if tz:
        idx = idx.tz_localize(tz)
    c = np.asarray(closes, float)
    return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1.0}, index=idx)


def test_an_unsorted_price_file_is_still_cut_at_the_as_of_date(bt_dirs, monkeypatch):  # noqa: F811
    unsorted = _frame(["2024-01-05", "2024-01-03", "2024-01-04", "2024-01-08"], [5, 3, 4, 8])
    monkeypatch.setattr(price_store, "load", lambda t: unsorted)
    price_store._DAYS.clear()
    got = price_store.get("UNSORTED.NS", as_of=dt.date(2024, 1, 4))
    assert sorted(got["close"].tolist()) == [3.0, 4.0]          # nothing after the 4th


def test_timezone_stamped_bars_keep_their_local_calendar_day(bt_dirs, monkeypatch):  # noqa: F811
    """A bar stamped 2024-01-04 00:00 IST is 2024-01-03 in UTC; it must count as the 4th."""
    ist = _frame(["2024-01-03", "2024-01-04", "2024-01-05"], [3, 4, 5], tz="Asia/Kolkata")
    monkeypatch.setattr(price_store, "load", lambda t: ist)
    price_store._DAYS.clear()
    got = price_store.get("IST.NS", as_of=dt.date(2024, 1, 4))
    assert got["close"].tolist() == [3.0, 4.0]


# --- the Renko research exit (bug fixed 19 Dec 2026) -------------------------------

from app.backtest import engine  # noqa: E402


def _days_frame(start, closes):
    idx = pd.bdate_range(start, periods=len(closes))
    c = np.asarray(closes, float)
    return pd.DataFrame({"open": c, "high": c, "low": c * 0.999, "close": c, "volume": 1e6},
                        index=idx)


def test_renko_remembers_the_trend_from_earlier_weeks(bt_dirs):  # noqa: F811
    """Bought at 100 on Mon 1 Jan, up to 130 by Fri 5 Jan (5% bricks: top 127.63,
    exit level 127.63 x 0.95^2 = 115.19). Week 2: 120 on Monday, 114 on Tuesday,
    so it must exit on Tuesday. Before the fix the history was never replayed:
    the top restarted at 100, Monday's 120 only lifted it to 115.76 (exit level
    104.5), and 114 looked fine: no exit."""
    price_store.save("RNK.NS", _days_frame("2024-01-01", [100, 108, 115, 122, 130, 120, 114, 113]))
    pf = Portfolio(cash=100_000.0)
    pf.buy("RNK", 100.0, 10_000.0, dt.date(2024, 1, 1), stop_multiplier=0.5)
    hits = engine._apply_stops(pf, [], dt.date(2024, 1, 8), dt.date(2024, 1, 12), 0.0,
                               renko={"kind": "pct", "brick_pct": 5, "reversal": 2})
    assert hits["symbols"] == ["RNK"]
    assert pf.trades[-1].reason == "renko_exit" and pf.trades[-1].date == dt.date(2024, 1, 9)


def test_an_atr_renko_with_a_zero_brick_never_exits_on_renko(bt_dirs):  # noqa: F811
    """Perfectly flat prices: ATR = 0, so the brick would never move. The Renko
    rule switches itself off for that holding; only the hard stop remains."""
    flat = [100.0] * 30
    df = _days_frame("2024-01-01", flat)
    df["low"] = df["close"]                                       # no range at all
    price_store.save("FLAT.NS", df)
    pf = Portfolio(cash=100_000.0)
    pf.buy("FLAT", 100.0, 10_000.0, dt.date(2024, 1, 29), stop_multiplier=0.5)
    hits = engine._apply_stops(pf, [], dt.date(2024, 2, 5), dt.date(2024, 2, 9), 0.0,
                               renko={"kind": "atr", "atr_mult": 2, "reversal": 2})
    assert hits["symbols"] == [] and "FLAT" in pf.holdings


# --- small research helpers: unmeasurable inputs ------------------------------------

def test_research_helpers_report_unmeasurable_inputs_as_such():
    short = _days_frame("2024-01-01", [100.0] * 10)
    assert np.isnan(engine._info_discreteness(short, window=252))
    falling = _days_frame("2024-01-01", list(np.linspace(130, 100, 130)))
    assert np.isnan(engine._fib_retracement(falling, window=126))      # high is the first bar
    # No bars in the week asked for, or a non-finite bar: no CPR.
    assert engine._weekly_cpr(short, dt.date(2025, 6, 6)) is None
    bad = short.copy()
    bad.iloc[-1, bad.columns.get_loc("close")] = np.nan
    assert engine._weekly_cpr(bad, short.index[-1].date()) is None


def test_residual_momentum_needs_overlapping_history():
    d = np.array(["2024-01-05", "2024-01-12"], dtype="datetime64[D]")
    other = np.array(["2023-01-06", "2023-01-13"], dtype="datetime64[D]")
    v = np.array([100.0, 101.0])
    assert np.isnan(engine._residual_score((d, v), (other, v), dt.date(2024, 1, 12), {}))


def test_reranking_skips_ineligible_names_and_drops_unscorable_ones():
    from app.schemas.scanner import ScannerCandidate
    cands = [ScannerCandidate(symbol="OUT", eligible=False, flags=["illiquid"]),
             ScannerCandidate(symbol="NOHIST", eligible=True, rank=1, score=5.0)]
    idx = (np.array(["2024-01-05"], dtype="datetime64[D]"), np.array([1.0]))
    out = engine._rerank_residual(cands, {}, idx, dt.date(2024, 1, 5), {})
    nohist = next(c for c in out if c.symbol == "NOHIST")
    assert nohist.eligible is False and nohist.rank is None and "insufficient_history" in nohist.flags
    out_c = next(c for c in out if c.symbol == "OUT")
    assert out_c.flags == ["illiquid"]                            # untouched


def test_trend_and_swing_helpers_refuse_unusable_prices():
    zero = _days_frame("2024-01-01", [100.0] * 125 + [0.0])           # log(0) is not finite
    assert np.isnan(engine._trend_r2(zero, window=126))
    gap = _days_frame("2024-01-01", [100.0 + i for i in range(126)])
    gap.iloc[60, gap.columns.get_loc("close")] = np.nan
    assert np.isnan(engine._fib_retracement(gap, window=126))
