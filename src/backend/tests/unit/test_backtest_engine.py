"""Backtest engine: execution mechanics, the weekly loop, and metrics.

The sanity checks here are the ones that catch a backtest lying to itself —
gap-down stop fills, costs actually reducing returns, RED weeks going to cash,
and the engine calling the same strategy core the live app uses.
"""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from app import config as app_config
from app.backtest import config as bt_config
from app.backtest import engine, metrics, price_store, universe
from app.backtest.costs import CostModel
from app.backtest.portfolio import Holding, Portfolio, Trade
from tests.unit.test_backtest_data import bt_dirs  # noqa: F401


# --- costs ------------------------------------------------------------------

def test_slippage_is_always_adverse():
    c = CostModel(cost_bps=0, slippage_bps=100)     # 1%
    assert c.fill_price(100.0, "buy") == pytest.approx(101.0)
    assert c.fill_price(100.0, "sell") == pytest.approx(99.0)


def test_charges_are_a_cost_on_both_sides():
    c = CostModel(cost_bps=30, slippage_bps=0)
    assert c.charges(100_000) == pytest.approx(300.0)
    assert c.charges(-100_000) == pytest.approx(300.0)


# --- portfolio --------------------------------------------------------------

def _pf(cash=1_000_000.0, **kw):
    return Portfolio(cash=cash, costs=CostModel(**kw))


def test_buy_sets_the_stop_at_fill_times_multiplier():
    pf = _pf(cost_bps=0, slippage_bps=0)
    pf.buy("AAA", 100.0, budget=100_000, on=dt.date(2024, 1, 1), stop_multiplier=0.80)

    h = pf.holdings["AAA"]
    assert h.qty == 1000 and h.entry_price == pytest.approx(100.0)
    assert h.stop_price == pytest.approx(80.0)
    assert pf.cash == pytest.approx(900_000)


def test_buy_cannot_overdraw_the_account():
    pf = _pf(cash=1000.0, cost_bps=30, slippage_bps=25)
    pf.buy("AAA", 100.0, budget=1_000_000, on=dt.date(2024, 1, 1), stop_multiplier=0.8)
    assert pf.cash >= 0


def test_buy_returns_none_when_it_cannot_afford_one_share():
    pf = _pf(cash=50.0)
    assert pf.buy("AAA", 100.0, budget=50, on=dt.date(2024, 1, 1), stop_multiplier=0.8) is None
    assert pf.holdings == {}


def test_sell_closes_the_whole_position():
    pf = _pf(cost_bps=0, slippage_bps=0)
    pf.buy("AAA", 100.0, budget=100_000, on=dt.date(2024, 1, 1), stop_multiplier=0.8)
    pf.sell("AAA", 120.0, dt.date(2024, 2, 1), reason="rank_exit")

    assert pf.holdings == {}
    assert pf.cash == pytest.approx(1_020_000)      # +20% on a tenth of capital
    assert pf.trades[-1].reason == "rank_exit"


def test_unpriced_holding_is_valued_at_cost_not_zero():
    """A missing quote means unknown, never worthless — otherwise equity craters
    the moment a ticker goes quiet."""
    pf = _pf(cost_bps=0, slippage_bps=0)
    pf.buy("AAA", 100.0, budget=100_000, on=dt.date(2024, 1, 1), stop_multiplier=0.8)
    assert pf.equity({}) == pytest.approx(1_000_000)


def test_liquidate_sells_everything_priceable():
    pf = _pf(cost_bps=0, slippage_bps=0)
    for s in ("AAA", "BBB"):
        pf.buy(s, 100.0, budget=100_000, on=dt.date(2024, 1, 1), stop_multiplier=0.8)

    pf.liquidate({"AAA": 110.0, "BBB": 90.0}, dt.date(2024, 2, 1), reason="regime_red")
    assert pf.holdings == {}
    assert all(t.reason == "regime_red" for t in pf.trades if t.side == "sell")


# --- metrics ----------------------------------------------------------------

def _curve(values, start="2024-01-05"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="W-FRI"))


def test_metrics_on_a_flat_curve_are_zero():
    m = metrics.compute(_curve([100.0] * 20))
    assert m.total_return_pct == 0.0 and m.sharpe == 0.0 and m.max_drawdown_pct == 0.0


def test_doubling_in_a_year_is_about_100_pct_cagr():
    m = metrics.compute(_curve(np.linspace(100, 200, 53)))
    assert m.total_return_pct == pytest.approx(100.0, abs=0.1)
    assert m.cagr_pct == pytest.approx(100.0, abs=5.0)


def test_max_drawdown_measures_peak_to_trough():
    m = metrics.compute(_curve([100, 120, 60, 80, 130]))
    assert m.max_drawdown_pct == pytest.approx(-50.0)     # 120 -> 60


def test_exposure_counts_weeks_holding_something():
    m = metrics.compute(_curve([100, 101, 102, 103]), exposure=[True, True, False, False])
    assert m.exposure_pct == 50.0


def test_metrics_survive_a_single_point_curve():
    m = metrics.compute(_curve([100.0]))
    assert m.weeks == 1 and m.cagr_pct == 0.0


def test_trade_stats_counts_round_trips():
    trades = [
        Trade(dt.date(2024, 1, 1), "AAA", "buy", 10, 100, 1000, 0),
        Trade(dt.date(2024, 2, 1), "AAA", "sell", 10, 120, 1200, 0),
        Trade(dt.date(2024, 1, 1), "BBB", "buy", 10, 100, 1000, 0),
        Trade(dt.date(2024, 2, 1), "BBB", "sell", 10, 80, 800, 0),
    ]
    s = metrics.trade_stats(trades)
    assert s["closed_trades"] == 2 and s["win_rate_pct"] == 50.0
    assert s["best_pnl"] == 200.0 and s["worst_pnl"] == -200.0


# --- the weekly loop --------------------------------------------------------

def _series(n, start="2020-01-01", drift=0.0015, seed=0, vol=0.012):
    rng = np.random.default_rng(seed)
    close = 100 * np.cumprod(1 + rng.normal(drift, vol, n))
    idx = pd.bdate_range(start, periods=n)
    return pd.DataFrame(
        {"open": close, "high": close * 1.02, "low": close * 0.98,
         "close": close, "volume": 5_000_000.0},
        index=idx,
    )


@pytest.fixture
def market(bt_dirs):  # noqa: F811
    """A small investable world: an index plus six names, all with long history."""
    index_ticker = app_config.get_index_option(app_config.DEFAULT_INDEX_ID).ticker
    price_store.save(index_ticker, _series(900, seed=1))

    members = []
    for i in range(6):
        sym = f"S{i}"
        price_store.save(f"{sym}.NS", _series(900, drift=0.002 - i * 0.0004, seed=10 + i))
        members.append(universe.UniverseMember(sym, f"Sector{i % 3}", "MIDSMALLCAP400"))
    universe.save("testu", members)
    return index_ticker


def _run(**kw):
    params = dict(universe_id="testu", starting_capital=1_000_000.0)
    params.update(kw)
    return engine.run_backtest(**params)


def test_run_produces_a_curve_and_metrics(market):
    res = _run()
    assert len(res["equity_curve"]) > 10
    assert res["metrics"]["weeks"] == len(res["equity_curve"])
    assert res["config"]["universe_size"] == 6
    assert res["benchmark_curve"]                       # buy & hold comparison


def test_equity_starts_at_the_starting_capital(market):
    res = _run(start=dt.date(2022, 1, 1))
    first = res["equity_curve"][0]["equity"]
    assert first == 1_000_000
    assert [r["date"] for r in res["equity_curve"]] == [
        r["date"] for r in res["benchmark_curve"]]


def test_end_date_does_not_execute_future_orders_or_repeat_marks(market):
    end = dt.date(2022, 6, 24)
    res = _run(start=dt.date(2022, 5, 6), end=end, filter_id="always_green")
    dates = [r["date"] for r in res["equity_curve"]]
    assert len(dates) == len(set(dates))
    assert dates[-1] == end.isoformat()
    assert all(t["date"] <= end.isoformat() for t in res["trades"])
    assert all(w["week_end"] < end.isoformat() for w in res["weeks"])


def test_missing_execution_open_does_not_fill_at_friday_close(market):
    kwargs = dict(start=dt.date(2022, 1, 7), end=dt.date(2022, 3, 25),
                  filter_id="always_green")
    baseline = _run(**kwargs)
    buy = next(t for t in baseline["trades"] if t["side"] == "buy")
    ticker = buy["symbol"] + ".NS"
    data = price_store.load(ticker)
    price_store.save(ticker, data.drop(pd.Timestamp(buy["date"])))
    result = _run(**kwargs)
    assert not any(t["symbol"] == buy["symbol"] and t["date"] == buy["date"]
                   for t in result["trades"])
    assert any(buy["symbol"] in w["unfilled_buys"] for w in result["weeks"])


def test_missing_exit_open_leaves_holding_and_reports_unfilled(market, monkeypatch):
    monkeypatch.setattr(engine.strategy, "decide_regime", lambda w, f: (
        "GREEN" if w.index[-1].date() == dt.date(2022, 1, 7) else "RED", "", None))
    kwargs = dict(start=dt.date(2022, 1, 7), end=dt.date(2022, 2, 4))
    baseline = _run(**kwargs)
    sell = next(t for t in baseline["trades"] if t["reason"] == "regime_red")
    ticker = sell["symbol"] + ".NS"
    price_store.save(ticker, price_store.load(ticker).drop(pd.Timestamp(sell["date"])))
    result = _run(**kwargs)
    assert not any(t["symbol"] == sell["symbol"] and t["date"] == sell["date"]
                   for t in result["trades"])
    assert any(sell["symbol"] in w["unfilled_exits"] for w in result["weeks"])
    assert any(t["symbol"] == sell["symbol"] and t["date"] > sell["date"]
               for t in result["trades"])


def test_missing_exit_blocks_buys_that_assumed_the_slot_was_free(market, monkeypatch):
    real_audit = engine.strategy.audit_holdings
    real_caps = engine.strategy.apply_caps

    def exit_held(*args, **kwargs):
        rows = real_audit(*args, **kwargs)
        if rows:
            rows[0].exit_flagged = True
        return rows

    def one_buy(*args, **kwargs):
        result = real_caps(*args, **kwargs)
        result.buys = result.buys[:1]
        return result

    monkeypatch.setattr(engine.strategy, "audit_holdings", exit_held)
    monkeypatch.setattr(engine.strategy, "apply_caps", one_buy)
    kwargs = dict(start=dt.date(2022, 1, 7), end=dt.date(2022, 2, 4),
                  filter_id="always_green")
    baseline = _run(**kwargs)
    sell = next(t for t in baseline["trades"] if t["side"] == "sell")
    ticker = sell["symbol"] + ".NS"
    price_store.save(ticker, price_store.load(ticker).drop(pd.Timestamp(sell["date"])))
    result = _run(**kwargs)
    week = next(w for w in result["weeks"] if sell["symbol"] in w["unfilled_exits"])
    assert week["blocked_buys"]
    assert not any(t["symbol"] in week["blocked_buys"] and t["date"] == sell["date"]
                   for t in result["trades"])


@pytest.mark.parametrize("price", [0.0, -1.0, float("nan"), float("inf")])
def test_invalid_execution_open_is_not_a_fill(price):
    frame = pd.DataFrame({"open": [price]}, index=pd.to_datetime(["2024-01-08"]))
    assert engine._open_price(frame, dt.date(2024, 1, 8)) is None


def test_costs_reduce_returns_monotonically(market):
    """A strategy that only works at zero cost is not a strategy."""
    free = _run(cost_bps=0, slippage_bps=0)["metrics"]["end_equity"]
    cheap = _run(cost_bps=10, slippage_bps=10)["metrics"]["end_equity"]
    dear = _run(cost_bps=100, slippage_bps=100)["metrics"]["end_equity"]
    assert free >= cheap >= dear


def test_red_regime_goes_to_cash(market, monkeypatch):
    monkeypatch.setattr(engine.strategy, "decide_regime",
                        lambda weekly, filt: ("RED", "Supertrend", 1.0))
    res = _run(cash_yield_pct=0.0)          # truly idle cash, to isolate the gate

    assert all(w["regime"] == "RED" for w in res["weeks"])
    assert all(w["buys"] == [] for w in res["weeks"])
    assert res["equity_curve"][-1]["positions"] == 0
    # Never invested, so equity is flat at the starting capital.
    assert res["metrics"]["end_equity"] == pytest.approx(1_000_000, rel=0.01)


def test_always_green_filter_deploys_capital(market):
    res = _run(filter_id="always_green")
    assert any(w["buys"] for w in res["weeks"])
    assert any(row["positions"] > 0 for row in res["equity_curve"])


def test_position_count_respects_the_portfolio_cap(market):
    res = _run(filter_id="always_green")
    assert max(row["positions"] for row in res["equity_curve"]) <= app_config.TARGET_PORTFOLIO_MAX


def test_stop_fills_at_the_gap_not_the_stop(bt_dirs):  # noqa: F811
    """A gap-down must fill at the open, below the stop — the optimistic
    alternative is how a backtest invents money it never had."""
    pf = Portfolio(cash=0.0, costs=CostModel(cost_bps=0, slippage_bps=0))
    pf.holdings["AAA"] = Holding(
        symbol="AAA", qty=100, entry_price=100.0, entry_date=dt.date(2024, 1, 1),
        stop_price=80.0)

    idx = pd.bdate_range("2024-01-01", periods=5)
    gap = pd.DataFrame({"open": [100, 100, 70, 75, 75], "high": [101] * 5,
                        "low": [99, 99, 68, 74, 74], "close": [100, 100, 70, 75, 75],
                        "volume": [1e6] * 5}, index=idx)
    price_store.save("AAA.NS", gap)

    out = engine._apply_stops(pf, ["AAA.NS"], idx[0].date(), idx[-1].date(), 0.0)

    assert out["symbols"] == ["AAA"]
    assert pf.trades[-1].price == pytest.approx(70.0)   # the gap, not 80
    assert pf.holdings == {}


def test_stop_checks_execution_day_and_applies_adverse_slippage(bt_dirs):  # noqa: F811
    pf = Portfolio(cash=0.0, costs=CostModel(cost_bps=0, slippage_bps=100))
    pf.holdings["AAA"] = Holding("AAA", 100, 100.0, dt.date(2024, 1, 1), 80.0)
    price_store.save("AAA.NS", pd.DataFrame(
        {"open": [70.0], "high": [75.0], "low": [68.0], "close": [72.0],
         "volume": [1e6]}, index=pd.to_datetime(["2024-01-08"])))
    out = engine._apply_stops(pf, ["AAA.NS"], dt.date(2024, 1, 8),
                              dt.date(2024, 1, 12), 0.0)
    assert out["symbols"] == ["AAA"]
    assert pf.trades[-1].price == pytest.approx(69.3)


def test_triggered_stop_with_invalid_open_fails_instead_of_inventing_fill(bt_dirs):  # noqa: F811
    pf = Portfolio(cash=0.0, costs=CostModel(0, 0))
    pf.holdings["AAA"] = Holding("AAA", 100, 100.0, dt.date(2024, 1, 1), 80.0)
    price_store.save("AAA.NS", pd.DataFrame(
        {"open": [float("nan")], "high": [75.0], "low": [68.0], "close": [72.0],
         "volume": [1e6]}, index=pd.to_datetime(["2024-01-08"])))
    with pytest.raises(engine.BacktestError, match="Cannot price stop for AAA"):
        engine._apply_stops(pf, ["AAA.NS"], dt.date(2024, 1, 8),
                            dt.date(2024, 1, 12), 0.0)


def test_stops_do_not_execute_without_a_complete_window():
    pf = _pf(cost_bps=0, slippage_bps=0)
    assert engine._apply_stops(pf, [], None, dt.date(2024, 1, 12), 42.0) == {
        "symbols": [], "traded_value": 42.0}


def test_empty_universe_is_a_clear_error(bt_dirs):  # noqa: F811
    universe.save("empty", [])
    with pytest.raises(engine.BacktestError, match="empty"):
        engine.run_backtest(universe_id="empty")


def test_missing_index_history_is_a_clear_error(bt_dirs):  # noqa: F811
    universe.save("u", [universe.UniverseMember("AAA")])
    with pytest.raises(engine.BacktestError, match="No cached history"):
        engine.run_backtest(universe_id="u")


def test_impossible_date_range_is_a_clear_error(market):
    with pytest.raises(engine.BacktestError, match="No tradable weeks"):
        _run(start=dt.date(2099, 1, 1))


def test_limitations_are_always_reported(market):
    res = _run()
    text = " ".join(res["limitations"]).lower()
    assert "survivorship" in text
    assert "fundamental veto" in text and "not" in text


def test_engine_uses_the_shared_strategy_core(market, monkeypatch):
    """If the engine ever forks the rules, this fails — that fork is the whole
    risk the pure core exists to prevent."""
    seen = {"caps": 0, "audit": 0, "technical": 0}
    real_caps = engine.strategy.apply_caps

    monkeypatch.setattr(engine.strategy, "apply_caps",
                        lambda *a, **k: (seen.__setitem__("caps", seen["caps"] + 1),
                                         real_caps(*a, **k))[1])
    real_audit = engine.strategy.audit_holdings
    monkeypatch.setattr(engine.strategy, "audit_holdings",
                        lambda *a, **k: (seen.__setitem__("audit", seen["audit"] + 1),
                                         real_audit(*a, **k))[1])
    real_tech = engine.strategy.evaluate_technical
    monkeypatch.setattr(engine.strategy, "evaluate_technical",
                        lambda *a, **k: (seen.__setitem__("technical", seen["technical"] + 1),
                                         real_tech(*a, **k))[1])

    _run(filter_id="always_green")
    assert all(v > 0 for v in seen.values()), seen


# --- RED-regime alt asset (park instead of idle cash) -----------------------

def test_alt_asset_is_bought_on_red_and_sold_on_green(bt_dirs, monkeypatch):  # noqa: F811
    """The parking asset must be held only while the regime is RED."""
    from app import config as app_config
    index_ticker = app_config.get_index_option(app_config.DEFAULT_INDEX_ID).ticker
    price_store.save(index_ticker, _series(900, seed=1))
    price_store.save("GOLDBEES.NS", _series(900, drift=0.0008, seed=99))
    price_store.save("S0.NS", _series(900, drift=0.002, seed=10))
    universe.save("u", [universe.UniverseMember("S0", "Auto", "MIDSMALLCAP400")])

    flips = {"n": 0}

    def alternating(weekly, filt):
        flips["n"] += 1
        return ("RED" if (flips["n"] // 20) % 2 else "GREEN", "Supertrend", 1.0)

    monkeypatch.setattr(engine.strategy, "decide_regime", alternating)
    res = engine.run_backtest(universe_id="u", alt_asset_id="gold",
                              starting_capital=1_000_000.0)

    parks = [t for t in res["trades"] if t["reason"] == "park_alt"]
    unparks = [t for t in res["trades"] if t["reason"] == "unpark_alt"]
    assert parks and unparks, "gold should have been parked and unparked"
    assert all(t["symbol"] == "GOLDBEES.NS" for t in parks + unparks)
    # Every RED stretch parks; every GREEN stretch releases it for equities.
    assert abs(len(parks) - len(unparks)) <= 1

    red_rows = [r for r in res["equity_curve"] if r["regime"] == "RED"]
    assert any(r["alt_value"] > 0 for r in red_rows)
    assert all(r["alt_value"] == 0 for r in res["equity_curve"] if r["regime"] == "GREEN")


def test_alt_asset_never_reaches_the_strategy_core(bt_dirs, monkeypatch):  # noqa: F811
    """Gold must never be ranked, rank-exited or stopped out like an equity."""
    from app import config as app_config
    price_store.save(app_config.get_index_option(app_config.DEFAULT_INDEX_ID).ticker,
                     _series(900, seed=1))
    price_store.save("GOLDBEES.NS", _series(900, seed=99))
    price_store.save("S0.NS", _series(900, drift=0.002, seed=10))
    universe.save("u", [universe.UniverseMember("S0", "Auto", "MIDSMALLCAP400")])

    monkeypatch.setattr(engine.strategy, "decide_regime",
                        lambda w, f: ("RED", "Supertrend", 1.0))
    res = engine.run_backtest(universe_id="u", alt_asset_id="gold")

    for w in res["weeks"]:
        assert "GOLDBEES.NS" not in w["held"]
        assert "GOLDBEES.NS" not in w["buys"] and "GOLDBEES.NS" not in w["exits"]
        assert "GOLDBEES.NS" not in w["stops_hit"]


def test_partial_allocation_leaves_the_rest_in_cash(bt_dirs, monkeypatch):  # noqa: F811
    from app import config as app_config
    price_store.save(app_config.get_index_option(app_config.DEFAULT_INDEX_ID).ticker,
                     _series(900, seed=1))
    price_store.save("GOLDBEES.NS", _series(900, seed=99))
    price_store.save("S0.NS", _series(900, seed=10))
    universe.save("u", [universe.UniverseMember("S0", "Auto", "MIDSMALLCAP400")])
    monkeypatch.setattr(engine.strategy, "decide_regime",
                        lambda w, f: ("RED", "Supertrend", 1.0))

    res = engine.run_backtest(universe_id="u", alt_asset_id="gold",
                              alt_allocation_pct=40.0, starting_capital=1_000_000.0)
    row = next(r for r in res["equity_curve"] if r["alt_value"] > 0)
    assert row["alt_value"] / row["equity"] == pytest.approx(0.40, abs=0.03)
    assert row["cash"] > 0                       # the other 60% stays in cash


def test_no_alt_asset_keeps_the_rulebook_behaviour(bt_dirs, monkeypatch):  # noqa: F811
    """Default is cash — the live rule — and must be unchanged."""
    from app import config as app_config
    price_store.save(app_config.get_index_option(app_config.DEFAULT_INDEX_ID).ticker,
                     _series(900, seed=1))
    price_store.save("S0.NS", _series(900, seed=10))
    universe.save("u", [universe.UniverseMember("S0", "Auto", "MIDSMALLCAP400")])
    monkeypatch.setattr(engine.strategy, "decide_regime",
                        lambda w, f: ("RED", "Supertrend", 1.0))

    res = engine.run_backtest(universe_id="u")
    assert all(r["alt_value"] == 0 for r in res["equity_curve"])
    assert not [t for t in res["trades"] if t["reason"] in ("park_alt", "unpark_alt")]
    assert res["config"]["alt_asset_id"] is None


def test_alt_asset_limitation_is_reported(bt_dirs, monkeypatch):  # noqa: F811
    from app import config as app_config
    price_store.save(app_config.get_index_option(app_config.DEFAULT_INDEX_ID).ticker,
                     _series(900, seed=1))
    price_store.save("GOLDBEES.NS", _series(900, seed=99))
    price_store.save("S0.NS", _series(900, seed=10))
    universe.save("u", [universe.UniverseMember("S0", "Auto", "MIDSMALLCAP400")])
    monkeypatch.setattr(engine.strategy, "decide_regime",
                        lambda w, f: ("RED", "Supertrend", 1.0))

    res = engine.run_backtest(universe_id="u", alt_asset_id="gold")
    assert any("GOLDBEES" in l and "2009" in l for l in res["limitations"])


def test_a_clipped_start_date_is_reported_not_silent(bt_dirs):  # noqa: F811
    """A 2010 start against a 2024 index quietly became a 2025 run — the run must
    say so, or the user reads results for a window they never asked for."""
    from app import config as app_config
    idx = app_config.get_index_option(app_config.DEFAULT_INDEX_ID).ticker
    price_store.save(idx, _series(600, start="2023-01-02", seed=1))
    price_store.save("S0.NS", _series(900, start="2020-01-01", seed=10))
    universe.save("u", [universe.UniverseMember("S0", "Auto", "MIDSMALLCAP400")])

    res = engine.run_backtest(universe_id="u", start=dt.date(2010, 1, 1),
                              filter_id="always_green")

    assert res["config"]["requested_start"] == "2010-01-01"
    assert res["config"]["start"] > "2010-01-01"
    assert res["config"]["start_clipped"] is True
    assert any("2010-01-01" in l and "warm-up" in l for l in res["limitations"])


def test_an_honoured_start_date_is_not_flagged(bt_dirs):  # noqa: F811
    from app import config as app_config
    idx = app_config.get_index_option(app_config.DEFAULT_INDEX_ID).ticker
    price_store.save(idx, _series(900, start="2020-01-01", seed=1))
    price_store.save("S0.NS", _series(900, start="2020-01-01", seed=10))
    universe.save("u", [universe.UniverseMember("S0", "Auto", "MIDSMALLCAP400")])

    res = engine.run_backtest(universe_id="u", start=dt.date(2022, 6, 1),
                              filter_id="always_green")
    assert res["config"]["start_clipped"] is False
    assert not any("warm-up" in l for l in res["limitations"])


def test_win_rate_separates_cash_weeks_from_losing_weeks():
    """Sitting in cash is not losing. Counting flat weeks as non-wins made a
    58%-invested strategy look like it won only a third of its weeks."""
    # weekly moves: +10%, flat(cash), +10%, flat(cash), -5%
    eq = _curve([100, 110, 110, 121, 121, 115])
    m = metrics.compute(eq, exposure=[True, True, False, True, False, True])

    assert m.win_rate_pct == 40.0                 # 2 of 5 moves > 0; flat weeks drag
    assert m.win_rate_invested_pct == pytest.approx(66.67, abs=0.1)
    assert m.exposure_pct == pytest.approx(66.67, abs=0.1)


def test_invested_win_rate_is_zero_without_exposure_data():
    m = metrics.compute(_curve([100, 110, 120]))
    assert m.win_rate_invested_pct == 0.0


def test_cash_yield_compounds_only_on_idle_cash(bt_dirs, monkeypatch):  # noqa: F811
    """A fixed yield on cash is the honest way to model a bond/liquid parking
    baseline — no ETF, no dividend-capture artifact, and it covers the full
    window. It must lift a mostly-cash (RED) run and leave a fully-invested
    run essentially unchanged."""
    from app import config as app_config
    idx = app_config.get_index_option(app_config.DEFAULT_INDEX_ID).ticker
    price_store.save(idx, _series(900, seed=1))
    price_store.save("S0.NS", _series(900, drift=0.002, seed=10))
    universe.save("u", [universe.UniverseMember("S0", "Auto", "MIDSMALLCAP400")])

    monkeypatch.setattr(engine.strategy, "decide_regime",
                        lambda w, f: ("RED", "Supertrend", 1.0))   # always cash
    flat = engine.run_backtest(universe_id="u", cash_yield_pct=0.0, apply_tax=False)
    paid = engine.run_backtest(universe_id="u", cash_yield_pct=7.0, apply_tax=False)

    assert paid["metrics"]["end_equity"] > flat["metrics"]["end_equity"]
    # ~7%/yr over the simulated span, give or take the warm-up.
    yrs = flat["metrics"]["weeks"] / 52
    assert paid["metrics"]["end_equity"] / flat["metrics"]["end_equity"] == \
        pytest.approx(1.07 ** yrs, rel=0.05)
    assert paid["config"]["cash_yield_pct"] == 7.0


def test_cash_yield_defaults_to_the_liquid_fund_assumption(bt_dirs, monkeypatch):  # noqa: F811
    """Spec v2.3: idle cash is parked in a liquid fund, so the default run must
    model that rather than money sitting at zero."""
    from app import config as app_config
    price_store.save(app_config.get_index_option(app_config.DEFAULT_INDEX_ID).ticker,
                     _series(900, seed=1))
    price_store.save("S0.NS", _series(900, seed=10))
    universe.save("u", [universe.UniverseMember("S0", "Auto", "MIDSMALLCAP400")])
    res = engine.run_backtest(universe_id="u")
    assert res["config"]["cash_yield_pct"] == bt_config.CASH_YIELD_PCT == 6.5
    assert any("liquid or overnight fund" in l for l in res["limitations"])


# --- technical veto switch (research knob) ------------------------------------

def _strike_everything(monkeypatch):
    """Make the technical veto strike every name, so its effect is unmistakable."""
    calls = {"n": 0}
    real = engine.strategy.evaluate_technical

    def strike_all(*a, **k):
        calls["n"] += 1
        return [r.model_copy(update={"struck": True}) for r in real(*a, **k)]

    monkeypatch.setattr(engine.strategy, "evaluate_technical", strike_all)
    return calls


def test_technical_veto_is_applied_by_default(market, monkeypatch):
    calls = _strike_everything(monkeypatch)
    res = _run(filter_id="always_green")

    assert calls["n"] > 0
    assert res["config"]["apply_technical_veto"] is True
    assert not [t for t in res["trades"] if t["side"] == "buy"]   # all struck
    assert not any("technical veto" in l.lower() for l in res["limitations"])


def test_technical_veto_can_be_switched_off(market, monkeypatch):
    calls = _strike_everything(monkeypatch)
    res = _run(filter_id="always_green", apply_technical_veto=False)

    assert calls["n"] == 0                                        # never consulted
    assert res["config"]["apply_technical_veto"] is False
    assert [t for t in res["trades"] if t["side"] == "buy"]       # names get bought
    assert any("technical veto" in l.lower() and "off" in l.lower()
               for l in res["limitations"])


# --- random-picks baseline (research knob) -----------------------------------

def test_rank_selection_is_the_default(market):
    res = _run(filter_id="always_green")
    assert res["config"]["selection"] == "rank"
    assert "random_seed" not in res["config"]
    assert not any("random picks" in l.lower() for l in res["limitations"])


def test_random_selection_replaces_the_ranking(market, monkeypatch):
    def no_audit(*a, **k):
        raise AssertionError("random picks must not consult the ranking audit")
    monkeypatch.setattr(engine.strategy, "audit_holdings", no_audit)

    res = _run(filter_id="always_green", selection="random", random_seed=7)
    assert res["config"]["selection"] == "random"
    assert res["config"]["random_seed"] == 7
    assert res["config"]["random_exit_pct"] == bt_config.RANDOM_EXIT_PCT
    assert [t for t in res["trades"] if t["side"] == "buy"]
    assert any("random picks" in l.lower() for l in res["limitations"])


def test_random_selection_is_reproducible_per_seed(market):
    a = _run(filter_id="always_green", selection="random", random_seed=1)
    b = _run(filter_id="always_green", selection="random", random_seed=1)
    assert a["trades"] == b["trades"]


def test_random_selection_still_applies_the_technical_veto(market, monkeypatch):
    _strike_everything(monkeypatch)
    res = _run(filter_id="always_green", selection="random", random_seed=3)
    assert not [t for t in res["trades"] if t["side"] == "buy"]


def test_random_exits_follow_the_configured_rate(market):
    never = _run(filter_id="always_green", selection="random", random_seed=2,
                 random_exit_pct=0.0, stop_multiplier=0.0)
    assert not [t for t in never["trades"] if t["reason"] == "rank_exit"]
    always = _run(filter_id="always_green", selection="random", random_seed=2,
                  random_exit_pct=100.0)
    assert [t for t in always["trades"] if t["reason"] == "rank_exit"]


def test_unknown_selection_is_a_clear_error(market):
    with pytest.raises(engine.BacktestError, match="selection"):
        _run(selection="astrology")


# --- 52-week-high filter (research knob) --------------------------------------

def test_high_proximity_helper():
    idx = pd.bdate_range("2020-01-01", periods=300)
    up = pd.DataFrame({"close": np.linspace(100, 200, 300)}, index=idx)
    assert engine._high_proximity(up) == pytest.approx(1.0)
    down = up.copy()
    down.iloc[-1, 0] = 150.0
    assert engine._high_proximity(down) == pytest.approx(150.0 / down["close"].iloc[-252:].max())
    assert engine._high_proximity(up.iloc[:100]) == float("-inf")     # not a full year
    assert engine._high_proximity(None) == float("-inf")


def test_high_filter_is_off_by_default(market):
    res = _run(filter_id="always_green")
    assert res["config"]["min_high_proximity"] is None
    assert not any("52-week-high filter" in l.lower() for l in res["limitations"])


def test_impossible_high_filter_blocks_every_buy(market):
    res = _run(filter_id="always_green", min_high_proximity=1.01)
    assert not [t for t in res["trades"] if t["side"] == "buy"]
    assert res["config"]["min_high_proximity"] == 1.01
    assert any("52-week-high filter" in l.lower() for l in res["limitations"])


def test_permissive_high_filter_changes_nothing(market):
    plain = _run(filter_id="always_green")
    loose = _run(filter_id="always_green", min_high_proximity=0.0)
    assert plain["trades"] == loose["trades"]


# --- smoothness filter (research knob) ---------------------------------------

def _closes(vals):
    return pd.DataFrame({"close": np.asarray(vals, dtype=float)},
                        index=pd.bdate_range("2020-01-01", periods=len(vals)))


def test_info_discreteness_separates_steady_from_jumpy():
    steady = _closes(100 * np.cumprod(np.full(300, 1.002)))        # every day up
    assert engine._info_discreteness(steady) == pytest.approx(-1.0)
    jumpy = np.full(300, 0.999)
    jumpy[[50, 150, 250]] = 1.30                                    # three jumps
    j = _closes(100 * np.cumprod(jumpy))
    assert float(j["close"].iloc[-1]) > float(j["close"].iloc[-253])  # still a winner
    assert engine._info_discreteness(j) > 0.9                       # mostly down days
    assert np.isnan(engine._info_discreteness(_closes(np.ones(100))))
    assert np.isnan(engine._info_discreteness(None))


def test_trend_r2_rewards_straight_up_trends():
    line = _closes(np.exp(np.linspace(0, 1, 200)))
    assert engine._trend_r2(line) == pytest.approx(1.0)
    down = _closes(np.exp(np.linspace(1, 0, 200)))
    assert engine._trend_r2(down) == 0.0
    rng = np.random.default_rng(0)
    noisy = _closes(np.exp(np.linspace(0, 0.2, 200) + rng.normal(0, 0.2, 200)))
    assert engine._trend_r2(noisy) < 0.5
    assert np.isnan(engine._trend_r2(_closes(np.ones(50))))


def test_smooth_enough_applies_the_threshold_direction():
    line = _closes(np.exp(np.linspace(0, 1, 300)))
    assert engine._smooth_enough(line, {"kind": "r2", "threshold": 0.9})
    assert engine._smooth_enough(line, {"kind": "id", "threshold": 0.0})
    assert not engine._smooth_enough(line, {"kind": "id", "threshold": -1.5})
    assert not engine._smooth_enough(None, {"kind": "r2", "threshold": 0.0})


def test_smoothness_filter_off_by_default_and_reported_when_on(market):
    assert _run(filter_id="always_green")["config"]["smoothness"] is None
    res = _run(filter_id="always_green", smoothness={"kind": "r2", "threshold": 1.01})
    assert not [t for t in res["trades"] if t["side"] == "buy"]     # impossible bar
    assert any("smoothness filter" in l.lower() for l in res["limitations"])


@pytest.mark.parametrize("bad", [{"kind": "vibes", "threshold": 0}, {"kind": "r2"}])
def test_bad_smoothness_rule_is_a_clear_error(market, bad):
    with pytest.raises(engine.BacktestError, match="smoothness"):
        _run(smoothness=bad)


# --- residual-momentum ranking (research knob) --------------------------------

def _weekly(values, start="2015-01-02"):
    idx = pd.date_range(start, periods=len(values), freq="W-FRI")
    return (idx.values.astype("datetime64[D]"), np.asarray(values, dtype=float))


def test_residual_score_matches_a_hand_calculation():
    rng = np.random.default_rng(1)
    rm = rng.normal(0.002, 0.03, 200)
    rs = 0.004 + 1.3 * rm + rng.normal(0, 0.02, 200)
    market = _weekly(100 * np.cumprod(np.r_[1.0, 1 + rm]))
    stock = _weekly(50 * np.cumprod(np.r_[1.0, 1 + rs]))
    friday = pd.Timestamp(market[0][-1]).date()
    rule = {"fit_weeks": 156, "min_weeks": 104, "form_weeks": 52, "skip_weeks": 4}

    r_s, r_m = rs[-156:], rm[-156:]
    b, a = np.polyfit(r_m, r_s, 1)
    e = (r_s - (a + b * r_m))[156 - 52: 156 - 4]
    assert engine._residual_score(stock, market, friday, rule) == pytest.approx(
        e.sum() / e.std(ddof=1), rel=1e-9)


def test_residual_score_ignores_weeks_after_the_friday():
    rng = np.random.default_rng(2)
    rm = rng.normal(0, 0.03, 200)
    market = _weekly(100 * np.cumprod(np.r_[1.0, 1 + rm]))
    s_vals = 100 * np.cumprod(np.r_[1.0, 1 + rm + rng.normal(0, 0.02, 200)])
    friday = pd.Timestamp(market[0][170]).date()
    rule = {"fit_weeks": 104, "min_weeks": 78, "form_weeks": 26, "skip_weeks": 0}
    before = engine._residual_score(_weekly(s_vals), market, friday, rule)
    s_vals[171:] *= 10                                   # wild future must not matter
    assert engine._residual_score(_weekly(s_vals), market, friday, rule) == pytest.approx(before)


def test_residual_score_needs_enough_history():
    market = _weekly(np.linspace(100, 120, 60))
    stock = _weekly(np.linspace(50, 70, 60))
    friday = pd.Timestamp(market[0][-1]).date()
    assert np.isnan(engine._residual_score(stock, market, friday, {"min_weeks": 104}))


def test_residual_ranking_reranks_and_is_reported(market):
    res = _run(filter_id="always_green", start=dt.date(2021, 6, 1),
               ranking={"kind": "residual", "fit_weeks": 52, "min_weeks": 30,
                        "form_weeks": 26, "skip_weeks": 0})
    assert res["config"]["ranking"]["kind"] == "residual"
    assert any("residual-momentum" in l.lower() for l in res["limitations"])


def test_unknown_ranking_is_a_clear_error(market):
    with pytest.raises(engine.BacktestError, match="ranking"):
        _run(ranking={"kind": "tea-leaves"})


# --- sector momentum and relative strength (research knobs) ------------------

def test_strong_sectors_ranks_by_median_member_return():
    def px(ret):                    # 100 for 11 days, then flat at 100 * (1 + ret)
        return _closes(np.r_[np.full(11, 100.0), np.full(126, 100.0 * (1 + ret))])
    prices = {"A1.NS": px(0.5), "A2.NS": px(0.4), "A3.NS": px(0.3),
              "B1.NS": px(0.1), "B2.NS": px(0.0), "B3.NS": px(-0.1),
              "C1.NS": px(0.9)}                       # one member: too few to rank
    sector_of = {"A1": "A", "A2": "A", "A3": "A", "B1": "B", "B2": "B", "B3": "B", "C1": "C"}
    assert engine._strong_sectors(prices, sector_of, {"top_frac": 0.5, "lookback": 126}) == {"A"}
    assert engine._strong_sectors(prices, sector_of, {"top_frac": 1.0}) == {"A", "B"}
    assert engine._strong_sectors(
        prices, sector_of, {"top_frac": 1.0, "min_members": 1}) == {"A", "B", "C"}


def test_strong_sectors_ignores_short_histories():
    prices = {"A1.NS": _closes(np.linspace(100, 200, 50))}
    assert engine._strong_sectors(prices, {"A1": "A"}, {"top_frac": 1.0}) == set()


def test_rs_above_average_compares_stock_against_index():
    idx = pd.bdate_range("2020-01-01", periods=300)
    index_close = pd.Series(np.full(300, 100.0), index=idx)
    leader = _closes(np.linspace(100, 200, 300))
    laggard = _closes(np.linspace(200, 100, 300))
    assert engine._rs_above_average(leader, index_close, 250)
    assert not engine._rs_above_average(laggard, index_close, 250)
    assert not engine._rs_above_average(leader.iloc[:100], index_close, 250)
    assert not engine._rs_above_average(None, index_close, 250)


def test_sector_and_rs_filters_are_off_by_default(market):
    cfg = _run(filter_id="always_green")["config"]
    assert cfg["sector_momentum"] is None and cfg["relative_strength"] is None


def test_sector_filter_is_reported_and_full_fraction_changes_nothing(market):
    plain = _run(filter_id="always_green")
    res = _run(filter_id="always_green", sector_momentum={"top_frac": 1.0, "min_members": 1})
    assert any("sector-momentum" in l.lower() for l in res["limitations"])
    assert plain["trades"] == res["trades"]


def test_rs_filter_is_reported(market):
    res = _run(filter_id="always_green", relative_strength={"window": 50})
    assert res["config"]["relative_strength"] == {"window": 50}
    assert any("relative-strength" in l.lower() for l in res["limitations"])


@pytest.mark.parametrize("kw", [{"sector_momentum": {"top_frac": 0}},
                                {"sector_momentum": {}},
                                {"relative_strength": {"window": 1}}])
def test_bad_sector_or_rs_rule_is_a_clear_error(market, kw):
    with pytest.raises(engine.BacktestError):
        _run(**kw)


# --- Renko exit (research knob) ----------------------------------------------

def test_pct_renko_trails_the_top_brick():
    r = engine._Renko({"kind": "pct", "brick_pct": 10, "reversal": 2}, base=100.0, atr=0.0)
    assert not r.exit_on(95.0)                 # 2 bricks below 100 is 81
    assert not r.exit_on(125.0)                # bricks at 110 and 121
    assert r.top == pytest.approx(121.0)
    assert not r.exit_on(98.1)                 # trigger is 121 * 0.81 = 98.01
    assert r.exit_on(98.0)


def test_atr_renko_uses_fixed_bricks():
    r = engine._Renko({"kind": "atr", "atr_mult": 2, "reversal": 2}, base=100.0, atr=2.5)
    assert r.b == pytest.approx(5.0)
    assert not r.exit_on(112.0)                # tops at 110
    assert not r.exit_on(100.5)
    assert r.exit_on(100.0)                    # 110 - 2 * 5


def test_atr_ignores_the_entry_day_and_after():
    idx = pd.bdate_range("2020-01-01", periods=30)
    df = pd.DataFrame({"high": 102.0, "low": 98.0, "close": 100.0}, index=idx)
    df.loc[idx[20]:, ["high", "low"]] = [150.0, 50.0]
    assert engine._atr(df, idx[20].date()) == pytest.approx(4.0)
    assert np.isnan(engine._atr(df, idx[5].date()))


def test_renko_is_off_by_default_and_reported_when_on(market):
    assert _run(filter_id="always_green")["config"]["renko"] is None
    res = _run(filter_id="always_green", stop_multiplier=0.0,
               renko={"kind": "pct", "brick_pct": 1, "reversal": 1})
    assert any("renko exit" in l.lower() for l in res["limitations"])
    assert any(t["reason"] == "renko_exit" for t in res["trades"])


def test_a_huge_renko_brick_changes_nothing(market):
    plain = _run(filter_id="always_green")
    wide = _run(filter_id="always_green", renko={"kind": "pct", "brick_pct": 90})
    assert plain["trades"] == wide["trades"]


@pytest.mark.parametrize("bad", [{"kind": "kagi"}, {"kind": "pct"},
                                 {"kind": "pct", "brick_pct": 100},
                                 {"kind": "pct", "brick_pct": 5, "reversal": 0}])
def test_bad_renko_rule_is_a_clear_error(market, bad):
    with pytest.raises(engine.BacktestError, match="Renko"):
        _run(renko=bad)


# --- CPR and Fibonacci entry filters (research knobs) -------------------------

def _ohlc(rows, start="2024-01-01"):          # rows of (high, low, close), weekdays
    idx = pd.bdate_range(start, periods=len(rows))
    return pd.DataFrame(rows, columns=["high", "low", "close"], index=idx)


def test_weekly_cpr_uses_only_the_week_ending_friday():
    # Mon 1 Jan 2024 .. Fri 12 Jan 2024: two full weeks.
    df = _ohlc([(10, 8, 9)] * 5 + [(120, 90, 110), (100, 95, 98), (105, 92, 100),
                                    (101, 96, 99), (104, 94, 102)])
    p, bottom, top = engine._weekly_cpr(df, dt.date(2024, 1, 12))
    assert p == pytest.approx((120 + 90 + 102) / 3)
    bc = (120 + 90) / 2
    assert (bottom, top) == (pytest.approx(min(bc, 2 * p - bc)),
                             pytest.approx(max(bc, 2 * p - bc)))
    prev = engine._weekly_cpr(df, dt.date(2024, 1, 12), weeks_back=1)
    assert prev[0] == pytest.approx(9.0)
    assert engine._weekly_cpr(None, dt.date(2024, 1, 12)) is None


def test_cpr_allows_needs_an_open_above_the_top():
    df = _ohlc([(10, 8, 9)] * 5 + [(110, 90, 100)] * 5)
    fri = dt.date(2024, 1, 12)
    top = engine._weekly_cpr(df, fri)[2]
    assert engine._cpr_allows(df, fri, top + 1, {"kind": "above_tc"})
    assert not engine._cpr_allows(df, fri, top - 1, {"kind": "above_tc"})
    assert engine._cpr_allows(df, fri, top + 1, {"kind": "above_tc_ascending"})
    falling = _ohlc([(210, 190, 200)] * 5 + [(110, 90, 100)] * 5)
    assert not engine._cpr_allows(falling, fri, 1000, {"kind": "above_tc_ascending"})


def test_fib_retracement_measures_the_giveback():
    up_then_back = np.r_[np.linspace(100, 200, 100), np.linspace(200, 150, 26)]
    assert engine._fib_retracement(_closes(up_then_back)) == pytest.approx(0.5)
    assert engine._fib_retracement(_closes(np.linspace(100, 200, 126))) == pytest.approx(0.0)
    assert np.isnan(engine._fib_retracement(_closes(np.linspace(200, 100, 126))))
    assert np.isnan(engine._fib_retracement(_closes(np.linspace(100, 200, 50))))


def test_cpr_and_fib_are_off_by_default(market):
    cfg = _run(filter_id="always_green")["config"]
    assert cfg["cpr"] is None and cfg["fibonacci"] is None


def test_full_fib_band_with_cpr_off_changes_little_and_is_reported(market):
    res = _run(filter_id="always_green", fibonacci={"min": 0.0, "max": 1.0})
    assert any("fibonacci entry filter" in l.lower() for l in res["limitations"])


def test_cpr_filter_skips_buys_and_reports_them(market):
    res = _run(filter_id="always_green", cpr={"kind": "above_tc"})
    assert any("cpr entry filter" in l.lower() for l in res["limitations"])
    assert all("entry_filtered" in w for w in res["weeks"])


@pytest.mark.parametrize("kw", [{"cpr": {"kind": "camarilla"}},
                                {"fibonacci": {"min": 0.6, "max": 0.4}},
                                {"fibonacci": {"min": 0.2}}])
def test_bad_cpr_or_fib_rule_is_a_clear_error(market, kw):
    with pytest.raises(engine.BacktestError):
        _run(**kw)


# --- bull-year research knobs: loosened veto, half exit on RED ---------------

def test_trim_sells_part_of_a_position_pro_rata():
    pf = _pf(cost_bps=0, slippage_bps=0)
    pf.buy("AAA", 100.0, budget=100_000, on=dt.date(2024, 1, 1), stop_multiplier=0.80)
    t = pf.trim("AAA", 0.5, 120.0, dt.date(2024, 2, 1), reason="regime_red_half")
    h = pf.holdings["AAA"]
    assert t.qty == 500 and h.qty == 500
    assert t.pnl == pytest.approx(500 * 20.0)              # half the basis, half the gain
    assert h.basis() == pytest.approx(50_000.0)
    assert h.stop_price == pytest.approx(80.0)              # the kept half keeps its stop
    assert pf.cash == pytest.approx(900_000 + 60_000)


def test_trim_of_everything_is_a_sell_and_bad_fractions_do_nothing():
    pf = _pf(cost_bps=0, slippage_bps=0)
    pf.buy("AAA", 100.0, budget=1_000, on=dt.date(2024, 1, 1), stop_multiplier=0.80)
    assert pf.trim("AAA", 0, 100.0, dt.date(2024, 2, 1)) is None
    assert pf.trim("NOPE", 0.5, 100.0, dt.date(2024, 2, 1)) is None
    pf.trim("AAA", 1.0, 100.0, dt.date(2024, 2, 1))
    assert "AAA" not in pf.holdings


def test_technical_overrides_reach_the_veto(market, monkeypatch):
    seen = {}
    real = engine.strategy.evaluate_technical

    def spy(shortlist, prices, **kw):
        seen.update(kw)
        return real(shortlist, prices, **kw)

    monkeypatch.setattr(engine.strategy, "evaluate_technical", spy)
    res = _run(filter_id="always_green", technical_overrides={"max_rsi": 1000})
    assert seen == {"max_rsi": 1000}
    assert any("technical veto loosened" in l.lower() for l in res["limitations"])


def test_half_exit_on_red_trims_instead_of_selling_all(market):
    full = _run()
    half = _run(red_action="half")
    assert half["config"]["red_action"] == "half"
    assert any("partial exit on red" in l.lower() for l in half["limitations"])
    assert any(t["reason"] == "regime_red" for t in full["trades"])     # the market has RED weeks
    assert any(t["reason"] == "regime_red_half" for t in half["trades"])
    assert not any(t["reason"] == "regime_red" for t in half["trades"])


@pytest.mark.parametrize("kw", [{"red_action": "panic"},
                                {"technical_overrides": {"max_pe": 5}}])
def test_bad_bull_year_knobs_are_clear_errors(market, kw):
    with pytest.raises(engine.BacktestError):
        _run(**kw)


# --- re-entry at the original entry price (research knob) --------------------

def test_reentry_rebuys_at_the_anchor_and_skips_the_rank_exit(market):
    res = _run(reentry={"max_wait_weeks": None})
    assert res["config"]["reentry"] == {"max_wait_weeks": None}
    assert any("re-entry at original price" in l.lower() for l in res["limitations"])
    trades = res["trades"]
    assert any(t["reason"] == "reentry" for t in trades)
    slip = 1 + bt_config.SLIPPAGE_BPS / 10_000
    anchor, mode = {}, {}
    for t in trades:
        s = t["symbol"]
        if t["side"] == "buy" and t["reason"].startswith("rank_"):
            anchor[s], mode[s] = t["price"], "ranked"
        elif t["side"] == "buy" and t["reason"] == "reentry":
            p = anchor[s]                     # always re-bought near the original fill
            assert p / 1.25 <= t["price"] / slip <= p * 1.25
            mode[s] = "reentry"
        elif t["side"] == "sell":
            if mode.get(s) == "reentry":       # a re-entry is never rank-exited
                assert t["reason"] != "rank_exit"


def test_reentry_off_by_default_changes_nothing(market):
    a, b = _run(), _run(reentry=None)
    assert a["metrics"] == b["metrics"]
    assert not any(t["reason"] == "reentry" for t in a["trades"])


def test_bad_reentry_window_is_a_clear_error(market):
    with pytest.raises(engine.BacktestError):
        _run(reentry={"max_wait_weeks": 0})


def test_reentry_only_after_loss_never_follows_a_profitable_exit(market):
    res = _run(reentry={"max_wait_weeks": None, "only_after_loss": True})
    last_sell = {}
    for t in res["trades"]:
        if t["side"] == "sell":
            last_sell[t["symbol"]] = t
        elif t["reason"] == "reentry":
            assert last_sell[t["symbol"]]["pnl"] < 0


# --- RED-week alternatives (X1-X3) --------------------------------------------

@pytest.mark.parametrize("action", ["freeze", "losers", "tighten"])
def test_red_alternatives_never_buy_in_red_and_never_sell_all(market, action):
    res = _run(red_action=action)
    assert res["config"]["red_action"] == action
    assert any("research rule" in l.lower() and "red" in l.lower() for l in res["limitations"])
    red_mondays = {w["week_end"] for w in res["weeks"] if w["regime"] == "RED"}
    assert red_mondays                                   # the market has RED weeks
    for w in res["weeks"]:
        if w["regime"] == "RED":
            assert w["buys"] == []
    reasons = {t["reason"] for t in res["trades"]}
    if action in ("freeze", "tighten"):
        assert "regime_red" not in reasons


def test_red_losers_sells_only_names_below_entry(market):
    res = _run(red_action="losers")
    entry = {}
    for t in res["trades"]:
        if t["side"] == "buy":
            entry[t["symbol"]] = t["price"]
        elif t["reason"] == "regime_red":
            # decided on Friday's close below entry; Monday's fill can differ a little
            assert t["price"] < entry[t["symbol"]] * 1.15


def test_red_tighten_raises_stops(market):
    full = _run()
    tight = _run(red_action="tighten")
    assert tight["metrics"] != full["metrics"]


def test_red_tighten_pct_is_used_and_validated(market):
    a = _run(red_action="tighten", red_tighten_pct=5)
    b = _run(red_action="tighten", red_tighten_pct=30)
    assert a["config"]["red_tighten_pct"] == 5
    assert a["metrics"] != b["metrics"]
    with pytest.raises(engine.BacktestError):
        _run(red_action="tighten", red_tighten_pct=0)


def test_red_trim_pct_is_used_and_validated(market):
    a = _run(red_action="half", red_trim_pct=25)
    b = _run(red_action="half", red_trim_pct=75)
    assert a["config"]["red_trim_pct"] == 25
    assert a["metrics"] != b["metrics"]
    with pytest.raises(engine.BacktestError):
        _run(red_action="half", red_trim_pct=100)


# --- fundamental filter (point-in-time quarterly results) ---------------------

class _StrikeAll:
    def __init__(self, *a, **k):
        pass

    def metrics(self, sym, as_of, price=None):
        return {"roe": -1.0}


def test_fundamental_filter_strikes_buys_and_is_reported(market, monkeypatch):
    monkeypatch.setattr(engine.fpit, "FundamentalsPIT", _StrikeAll)
    res = _run(filter_id="always_green", fundamental_filter={"min_roe": 0.15})
    assert not any(t["side"] == "buy" for t in res["trades"])
    assert res["config"]["fundamental_checks"]["struck"] > 0
    assert any("fundamental filter" in l.lower() for l in res["limitations"])


def test_bad_fundamental_filter_is_a_clear_error(market):
    with pytest.raises(engine.BacktestError):
        _run(fundamental_filter={"max_debt": 1})


class _PassAll(_StrikeAll):
    def metrics(self, sym, as_of, price=None):
        return {"roe": 0.30}                       # known, and above the bar


def test_names_that_pass_the_fundamental_filter_are_still_bought(market, monkeypatch):
    """Eliminate-only: a filter every name passes changes nothing about the buys."""
    monkeypatch.setattr(engine.fpit, "FundamentalsPIT", _PassAll)
    res = _run(filter_id="always_green", fundamental_filter={"min_roe": 0.15})
    base = _run(filter_id="always_green")
    checks = res["config"]["fundamental_checks"]
    assert checks["checked"] > 0 and checks["struck"] == 0 and checks["unknown"] == 0
    assert [t for t in res["trades"] if t["side"] == "buy"] == \
        [t for t in base["trades"] if t["side"] == "buy"]


def test_reentry_respects_its_wait_window_slots_and_cash(market, monkeypatch):
    """A 1-week wait lets pending re-entries expire; with 2 slots at 45% each, a
    re-entry can also be refused for want of a slot or of cash. Each limit can
    only remove re-entries, never add them."""
    monkeypatch.setattr(app_config, "TARGET_PORTFOLIO_MAX", 2)
    kw = dict(position_weight_pct=45.0, rank_exit_threshold=2)       # frequent exits
    unlimited = _run(reentry={"max_wait_weeks": None}, **kw)
    short = _run(reentry={"max_wait_weeks": 1}, **kw)
    n = lambda r: sum(t["reason"] == "reentry" for t in r["trades"])   # noqa: E731
    assert n(unlimited) > 0 and n(short) <= n(unlimited)
    for res in (short, unlimited):
        assert max(r["positions"] for r in res["equity_curve"]) <= 2


def test_reentries_need_a_bar_that_day_and_enough_cash(market, monkeypatch):
    """No stock trades on Wed 16 Mar 2022, so nothing is re-bought that day. With
    3 slots at 45% each, a third position can never be afforded, so a re-entry
    into the free slot is refused for want of cash: cash never goes negative."""
    monkeypatch.setattr(app_config, "TARGET_PORTFOLIO_MAX", 3)
    for i in range(6):
        df = price_store.load(f"S{i}.NS")
        price_store.save(f"S{i}.NS", df.drop(pd.Timestamp("2022-03-16")))
    res = _run(position_weight_pct=45.0, rank_exit_threshold=2,
               reentry={"max_wait_weeks": None})
    assert not [t for t in res["trades"] if t["date"] == "2022-03-16"]
    assert all(r["cash"] >= 0 for r in res["equity_curve"])
    assert max(r["positions"] for r in res["equity_curve"]) <= 2      # never a third
