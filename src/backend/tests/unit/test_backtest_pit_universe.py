"""Survivorship-free research runs: point-in-time membership, the NSE price
source, delisting exits and the unknown-sector bucket."""

import datetime as dt

import pandas as pd
import pytest

from app.backtest import config as bt_config
from app.backtest import engine, price_store, universe
from tests.unit.test_backtest_data import bt_dirs  # noqa: F401
from tests.unit.test_backtest_engine import _series, market  # noqa: F401

START, END = dt.date(2022, 1, 7), dt.date(2022, 9, 30)


def _run(**kw):
    params = dict(universe_id="testu", starting_capital=1_000_000.0, start=START, end=END,
                  filter_id="always_green", apply_technical_veto=False)
    params.update(kw)
    return engine.run_backtest(**params)


def _membership(rows):
    pd.DataFrame(rows, columns=["effective_from", "symbol", "sleeve"]).to_csv(
        bt_config.UNIVERSES_DIR / "testu.membership.csv", index=False)


# --- membership schedule ------------------------------------------------------

def test_a_universe_without_a_membership_file_is_fixed(market):  # noqa: F811
    assert universe.load_membership("testu") is None


def test_active_on_uses_the_latest_membership_in_force(bt_dirs):  # noqa: F811
    _membership([("2022-03-01", "AAA", "MIDSMALLCAP400"),
                 ("2022-09-01", "BBB", "MICROCAP250")])
    sched = universe.load_membership("testu")
    assert universe.active_on(sched, dt.date(2022, 2, 28)) == {}
    assert universe.active_on(sched, dt.date(2022, 3, 1)) == {"AAA": "MIDSMALLCAP400"}
    assert universe.active_on(sched, dt.date(2023, 1, 1)) == {"BBB": "MICROCAP250"}


def test_only_that_periods_members_are_bought(market):  # noqa: F811
    _membership([("2021-01-01", s, "MIDSMALLCAP400") for s in ("S3", "S4", "S5")]
                + [("2022-06-01", s, "MIDSMALLCAP400") for s in ("S0", "S1")])
    res = _run()
    buys = [t for t in res["trades"] if t["side"] == "buy"]
    assert buys
    for t in buys:
        allowed = {"S3", "S4", "S5"} if t["date"] < "2022-06-01" else {"S0", "S1"}
        assert t["symbol"] in allowed, t
    assert res["config"]["point_in_time_universe"] is True
    assert any("Point-in-time" in x for x in res["limitations"])
    assert not any(x.startswith("Fixed universe") for x in res["limitations"])


def test_a_holding_that_leaves_the_universe_is_exited(market):  # noqa: F811
    _membership([("2021-01-01", s, "MIDSMALLCAP400") for s in ("S0", "S1", "S2")]
                + [("2022-06-01", s, "MIDSMALLCAP400") for s in ("S3", "S4")])
    res = _run()
    held_after = {s for w in res["weeks"] if w["week_end"] >= "2022-06-10" for s in w["held"]}
    assert not held_after & {"S0", "S1", "S2"}
    assert any(t["side"] == "sell" and t["symbol"] in {"S0", "S1", "S2"}
               and t["reason"] == "rank_exit" for t in res["trades"])


def test_microcap_sleeve_follows_the_membership(market, monkeypatch):  # noqa: F811
    seen = []
    real = engine.strategy.apply_caps

    def spy(survivors, held, micro, **kw):
        seen.append(set(micro))
        return real(survivors, held, micro, **kw)

    monkeypatch.setattr(engine.strategy, "apply_caps", spy)
    _membership([("2021-01-01", "S0", "MICROCAP250"), ("2021-01-01", "S1", "MIDSMALLCAP400")])
    _run(end=dt.date(2022, 2, 25))
    assert seen and all(m == {"S0"} for m in seen)


# --- NSE price source ---------------------------------------------------------

def test_nse_source_reads_stocks_from_its_own_store_and_index_from_default(
        bt_dirs, monkeypatch, tmp_path):  # noqa: F811
    nse = tmp_path / "nse"
    nse.mkdir()
    monkeypatch.setattr(bt_config, "NSE_PRICES_DIR", nse)
    price_store.save("AAA.NS", _series(10, seed=1))          # yfinance cache
    price_store.save("^IDX", _series(10, seed=2))
    alt = _series(10, seed=3)
    alt.to_parquet(nse / "AAA.NS.parquet")
    price_store.set_source(nse)
    try:
        assert price_store.load("AAA.NS")["close"].iloc[0] == pytest.approx(alt["close"].iloc[0])
        assert price_store.load("^IDX") is not None
    finally:
        price_store.set_source(None)
    assert price_store.load("AAA.NS")["close"].iloc[0] != pytest.approx(alt["close"].iloc[0])


def test_run_resets_the_price_source_even_on_error(bt_dirs, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(bt_config, "NSE_PRICES_DIR", tmp_path)
    with pytest.raises(FileNotFoundError):
        engine.run_backtest(universe_id="nope", price_source="nse")
    assert price_store._SOURCE_DIR is None


def test_unknown_price_source_is_refused(bt_dirs):  # noqa: F811
    with pytest.raises(engine.BacktestError):
        engine.run_backtest(universe_id="testu", price_source="bloomberg")


def test_price_source_is_recorded(market):  # noqa: F811
    assert _run(end=dt.date(2022, 2, 25))["config"]["price_source"] == "yfinance"


# --- delisting ------------------------------------------------------------------

def _first_buy(res):
    return next(t for t in res["trades"] if t["side"] == "buy")


def test_a_holding_that_stops_trading_is_closed_at_last_close_less_haircut(market):  # noqa: F811
    base = _run()
    b = _first_buy(base)
    t = b["symbol"] + ".NS"
    df = price_store.load(t)
    cut = pd.Timestamp(b["date"]) + pd.Timedelta(days=21)
    price_store.save(t, df[df.index <= cut])
    last = float(df[df.index <= cut]["close"].iloc[-1])

    frozen = _run()                                    # no delisting rule: stuck
    assert not any(x["reason"] == "delisted" for x in frozen["trades"])

    res = _run(delist_after_days=10, delist_loss_pct=30.0)
    sells = [x for x in res["trades"] if x["reason"] == "delisted"]
    assert [x["symbol"] for x in sells] == [b["symbol"]]
    assert sells[0]["price"] == pytest.approx(last * 0.7, rel=1e-4)
    assert res["config"]["delisted_exits"] == 1
    assert any(b["symbol"] in w["delisted"] for w in res["weeks"])


def test_delist_parameters_are_validated(market):  # noqa: F811
    with pytest.raises(engine.BacktestError):
        _run(delist_after_days=0)
    with pytest.raises(engine.BacktestError):
        _run(delist_loss_pct=120)


# --- unknown sectors ------------------------------------------------------------

def test_unknown_sectors_are_separate_unless_shared(market):  # noqa: F811
    universe.save("testu", [universe.UniverseMember(f"S{i}", f"UNK-S{i}", "MIDSMALLCAP400")
                            for i in range(6)])
    own = _run(end=dt.date(2022, 3, 25))
    shared = _run(end=dt.date(2022, 3, 25), shared_unknown_sector=True)
    most = lambda r: max(len(w["held"]) for w in r["weeks"])  # noqa: E731
    assert most(own) > 3
    assert most(shared) <= 3


# --- pending-action research veto -------------------------------------------------

def test_pending_action_veto_strikes_buys_before_an_ex_date(market, monkeypatch, tmp_path):  # noqa: F811
    base = _run(end=dt.date(2022, 3, 25))
    b = _first_buy(base)
    f = tmp_path / "events.csv"
    ex = dt.date.fromisoformat(b["date"]) + dt.timedelta(days=20)
    pd.DataFrame([{"symbol": b["symbol"], "ex_date": ex.isoformat(), "kind": "scheme",
                   "subject": "Scheme Of Demerger"}]).to_csv(f, index=False)
    monkeypatch.setattr(bt_config, "STRUCTURAL_EVENTS", f)
    res = _run(end=dt.date(2022, 3, 25), pending_action_veto={"window_days": 45})
    assert not any(t["side"] == "buy" and t["symbol"] == b["symbol"] and t["date"] < ex.isoformat()
                   for t in res["trades"])
    assert res["config"]["pending_action_struck"] >= 1
    # a kind not selected never strikes
    other = _run(end=dt.date(2022, 3, 25),
                 pending_action_veto={"window_days": 45, "kinds": ["rights"]})
    assert other["config"]["pending_action_struck"] == 0


def test_pending_action_veto_needs_a_window(market):  # noqa: F811
    with pytest.raises(engine.BacktestError):
        _run(pending_action_veto={"window_days": 0})


# --- pledge research veto -------------------------------------------------------

def _pledge_file(tmp_path, monkeypatch, rows):
    f = tmp_path / "pledges.csv"
    pd.DataFrame(rows, columns=["symbol", "quarter", "visible", "pledge_pct_promoter",
                                "pledge_pct_total"]).to_csv(f, index=False)
    monkeypatch.setattr(bt_config, "PLEDGE_DATA", f)


def test_pledge_veto_strikes_only_after_the_filing_is_visible(market, monkeypatch, tmp_path):  # noqa: F811
    base = _run(end=dt.date(2022, 3, 25))
    b = _first_buy(base)
    _pledge_file(tmp_path, monkeypatch, [
        (b["symbol"], "2021-12-31", "2021-01-15", 45.0, 20.0)])      # visible long before
    res = _run(end=dt.date(2022, 3, 25), pledge_veto={"max_pct": 20})
    assert not any(t["side"] == "buy" and t["symbol"] == b["symbol"] for t in res["trades"])
    assert res["config"]["pledge_checks"]["struck"] >= 1
    # total-shares basis: 20% is not ABOVE 20 -> passes
    tot = _run(end=dt.date(2022, 3, 25), pledge_veto={"max_pct": 20, "basis": "total"})
    assert tot["config"]["pledge_checks"]["struck"] == 0
    # a filing not yet broadcast on the decision Friday is invisible -> unknown -> passes
    _pledge_file(tmp_path, monkeypatch, [(b["symbol"], "2022-03-31", "2023-01-01", 90.0, 60.0)])
    later = _run(end=dt.date(2022, 3, 25), pledge_veto={"max_pct": 20})
    assert later["config"]["pledge_checks"]["struck"] == 0
    assert later["config"]["pledge_checks"]["unknown"] >= 1


def test_pledge_veto_validates_its_settings(market, monkeypatch, tmp_path):  # noqa: F811
    _pledge_file(tmp_path, monkeypatch, [])
    with pytest.raises(engine.BacktestError):
        _run(pledge_veto={"max_pct": 120})
    with pytest.raises(engine.BacktestError):
        _run(pledge_veto={"max_pct": 20, "basis": "free_float"})


# --- tiered cash yield (home-loan overdraft research) -------------------------

def _final(res):
    return res["equity_curve"][-1]["equity"]


def test_one_taxed_tier_matches_the_flat_cash_yield(market):  # noqa: F811
    flat = _run(cash_yield_pct=6.5, position_weight_pct=30.0)
    tiered = _run(cash_yield_pct=6.5, position_weight_pct=30.0,
                  cash_tiers=[{"upto": None, "pct": 6.5, "taxed": True}])
    assert _final(tiered) == pytest.approx(_final(flat), rel=1e-9)
    assert tiered["config"]["cash_tax_free_income"] == 0


def test_tax_free_tier_beats_taxed_and_respects_its_cap(market):  # noqa: F811
    kw = dict(position_weight_pct=30.0, apply_tax=True)
    taxed = _run(cash_tiers=[{"upto": None, "pct": 8.0, "taxed": True}], **kw)
    free = _run(cash_tiers=[{"upto": None, "pct": 8.0, "taxed": False}], **kw)
    capped = _run(cash_tiers=[{"upto": 1000.0, "pct": 8.0, "taxed": False},
                              {"upto": None, "pct": 0.0, "taxed": True}], **kw)
    assert _final(free) > _final(taxed)
    assert free["config"]["cash_tax_free_income"] > 0
    weeks = len(capped["equity_curve"])
    assert 0 < capped["config"]["cash_tax_free_income"] <= 1000.0 * 0.08 * weeks / 52 * 1.01


def test_cash_tiers_must_increase(market):  # noqa: F811
    with pytest.raises(engine.BacktestError):
        _run(cash_tiers=[{"upto": 500.0, "pct": 8.0}, {"upto": 100.0, "pct": 6.5}])


def test_rebound_mode_validates_its_settings(market):  # noqa: F811
    with pytest.raises(engine.BacktestError):
        _run(rebound_mode={"fall_pct": 0, "weeks": 26})
    with pytest.raises(engine.BacktestError):
        _run(rebound_mode={"fall_pct": 30, "weeks": 0})


def test_rebound_mode_without_a_red_spell_changes_nothing(market):  # noqa: F811
    base = _run(apply_technical_veto=True)
    rb = _run(apply_technical_veto=True, rebound_mode={"fall_pct": 30, "weeks": 26})
    assert _final(rb) == pytest.approx(_final(base), rel=1e-12)
    assert rb["config"]["rebound_triggers"] == []
    assert rb["config"]["rebound_weeks_veto_off"] == 0


def test_contribution_validates_its_settings(market):  # noqa: F811
    with pytest.raises(engine.BacktestError):
        _run(contribution={"amount": 0})
    with pytest.raises(engine.BacktestError):
        _run(contribution={"amount": 100_000, "topup": "average_down"})
    with pytest.raises(engine.BacktestError):
        _run(contribution={"amount": 100_000, "topup": "ranked"})
    with pytest.raises(engine.BacktestError):
        _run(contribution={"amount": 100_000, "band": 1.5})


def test_contribution_deposits_monthly_and_keeps_the_books(market):  # noqa: F811
    res = _run(contribution={"amount": 100_000, "topup": "none"})
    c = res["config"]["contribution"]
    # Jan 7 start, Sep 30 end: one deposit on the first Friday of Feb..Sep.
    assert c["deposits"] == 8
    assert c["invested"] == pytest.approx(1_000_000 + 8 * 100_000)
    assert c["end_equity"] == pytest.approx(_final(res))
    rows = res["equity_curve"]
    # The NAV ignores deposits: it starts at the starting capital and every
    # step is a pure return (equity jumps at a deposit, NAV does not).
    assert rows[0]["nav"] == pytest.approx(1_000_000)
    assert res["metrics"]["end_equity"] == pytest.approx(rows[-1]["nav"])
    assert -100 < c["xirr_pct"] < 1_000 and -100 < c["benchmark"]["xirr_pct"] < 1_000


def test_contribution_topups_put_the_idle_money_to_work(market):  # noqa: F811
    none = _run(position_weight_pct=30.0, contribution={"amount": 300_000, "topup": "none"})
    c0 = none["config"]["contribution"]
    assert c0["topup_buys"] == 0
    assert not any(t["reason"] == "sip_topup" for t in none["trades"])
    for mode, extra in (("below", {}), ("ranked", {"rank_max": 20}), ("reset", {})):
        res = _run(position_weight_pct=30.0,
                   contribution={"amount": 300_000, "topup": mode, **extra})
        c = res["config"]["contribution"]
        assert c["deposits"] == c0["deposits"] == 8
        assert c["topup_buys"] > 0
        assert c["topup_buys"] == sum(t["reason"] == "sip_topup" for t in res["trades"])
        assert c["avg_cash_pct"] < c0["avg_cash_pct"]
        if mode != "reset":
            assert c["reset_trims"] == 0


def test_xirr_of_a_simple_flow_is_exact():
    from app.backtest import metrics
    d0 = dt.date(2020, 1, 1)
    # 100 in, 110 back after exactly 365.25 days -> 10%
    flows = [(d0, -100.0), (d0 + dt.timedelta(days=365), 110.0)]
    assert metrics.xirr_pct(flows) == pytest.approx(10.0 * 365.25 / 365.25, abs=0.05)
