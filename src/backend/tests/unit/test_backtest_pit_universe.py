"""Survivorship-free research runs: point-in-time membership, the NSE price
source, delisting exits and the unknown-sector bucket."""

import datetime as dt

import numpy as np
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


# --- capacity (CAP1, 19 Dec 2026) --------------------------------------------------

def test_capacity_validates_its_settings(market):  # noqa: F811
    with pytest.raises(engine.BacktestError):
        _run(capacity={"participation_pct": 0})
    with pytest.raises(engine.BacktestError):
        _run(capacity={"participation_pct": 150})
    with pytest.raises(engine.BacktestError):
        _run(capacity={"participation_pct": 1, "median_window": 0})


def test_ample_liquidity_leaves_the_run_unchanged(market):  # noqa: F811
    """~Rs 50 Cr traded a day per name: 1% is far above a Rs 3 L position."""
    base = _run(position_weight_pct=30.0, rank_exit_threshold=2)
    capped = _run(position_weight_pct=30.0, rank_exit_threshold=2,
                  capacity={"participation_pct": 1.0})
    c = capped["config"]["capacity"]
    assert _final(capped) == pytest.approx(_final(base), rel=1e-12)
    assert (c["unfilled_buy_pct"], c["partial_buys"], c["skipped_buys"], c["capped_sells"]) == \
        (0.0, 0, 0, 0)
    assert 0 < c["max_order_pct_of_day_value"] < 1.0


def test_thin_liquidity_fills_buys_only_partly(market):  # noqa: F811
    """0.001% of ~Rs 50 Cr = ~Rs 5,000 a day against Rs 3 L positions."""
    res = _run(position_weight_pct=30.0, capacity={"participation_pct": 0.001})
    c = res["config"]["capacity"]
    assert c["partial_buys"] > 0 and c["unfilled_buy_pct"] > 90
    assert c["max_order_pct_of_day_value"] <= 0.001 + 1e-9
    for tr in (x for x in res["trades"] if x["side"] == "buy"):   # each within its own day
        bar = price_store.load(f"{tr['symbol']}.NS").loc[tr["date"]]
        assert tr["value"] <= 0.001 / 100 * float(bar["close"] * bar["volume"]) + 1e-6


def test_a_large_sale_is_spread_over_sessions_when_liquidity_dries_up(market):  # noqa: F811
    """Volumes collapse 1,000x in May 2022: positions bought before can then sell
    only ~Rs 5,000 a day, so exits take many sessions (and stay exposed)."""
    for i in range(6):
        df = price_store.load(f"S{i}.NS")
        df.loc[df.index >= "2022-05-02", "volume"] = 5_000.0
        price_store.save(f"S{i}.NS", df)
    res = _run(position_weight_pct=30.0, rank_exit_threshold=2,
               capacity={"participation_pct": 1.0})
    c = res["config"]["capacity"]
    assert c["capped_sells"] > 0 and c["max_sell_sessions"] > 1
    sells = {}
    for t in res["trades"]:
        if t["side"] == "sell" and t["date"] >= "2022-05-02":
            sells.setdefault(t["symbol"], []).append(t["date"])
    assert any(len(set(d)) > 1 for d in sells.values())        # one exit, several days
    # Slow-sales diagnostic: every finished sale over 5 sessions is listed, plus the
    # ones still open; each lists its symbol, sessions and how far over capacity it began.
    slow = c["slow_sells"]
    assert {x["symbol"] for x in slow if not x["done"]} == set(c["still_selling_at_end"])
    assert slow and all(x["sessions"] > 5 or not x["done"] for x in slow)
    assert all(x["value_over_capacity"] is None or x["value_over_capacity"] > 1 for x in slow)
    assert max(x["sessions"] for x in slow if x["done"]) == c["max_sell_sessions"]
    uncapped_sells = _run(position_weight_pct=30.0, rank_exit_threshold=2,
                          capacity={"participation_pct": 1.0, "sells": False})
    assert uncapped_sells["config"]["capacity"]["capped_sells"] == 0


def test_a_position_still_being_sold_keeps_its_slot(market, monkeypatch):  # noqa: F811
    """Reviewer's case: a part-sold exit must not free its slot for a replacement.
    3 slots at 20% each (cash would allow 5): with volumes collapsed, exits drag on
    for weeks, yet the portfolio never holds more than 3 names."""
    from app import config as app_config
    monkeypatch.setattr(app_config, "TARGET_PORTFOLIO_MAX", 3)
    for i in range(6):
        df = price_store.load(f"S{i}.NS")
        df.loc[df.index >= "2022-05-02", "volume"] = 5_000.0
        price_store.save(f"S{i}.NS", df)
    res = _run(position_weight_pct=20.0, rank_exit_threshold=2,
               capacity={"participation_pct": 1.0})
    c = res["config"]["capacity"]
    assert c["capped_sells"] > 0
    assert c["max_positions"] <= 3
    assert max(r["positions"] for r in res["equity_curve"]) <= 3
    assert c["buys_blocked_by_unfinished_exits"] > 0 or any(
        w["blocked_buys"] for w in res["weeks"])


def _collapse_volumes():
    for i in range(6):
        df = price_store.load(f"S{i}.NS")
        df.loc[df.index >= "2022-05-02", "volume"] = 5_000.0
        price_store.save(f"S{i}.NS", df)


def test_a_part_sold_exit_still_counts_against_the_sector_cap(market, monkeypatch):  # noqa: F811
    """Reviewer's case: S0/S3, S1/S4 and S2/S5 share sectors; one name per sector.
    A part-sold exit must block a same-sector replacement on the actual Monday book."""
    from app import config as app_config
    monkeypatch.setattr(app_config, "TARGET_PORTFOLIO_MAX", 3)
    monkeypatch.setattr(app_config, "MAX_PER_SECTOR", 1)
    _collapse_volumes()
    res = _run(position_weight_pct=20.0, rank_exit_threshold=2,
               capacity={"participation_pct": 1.0})
    c = res["config"]["capacity"]
    assert c["capped_sells"] > 0
    assert c["max_sector_count"] <= 1
    assert c["max_positions_after_buys"] <= 3


def test_a_part_sold_exit_still_counts_against_the_microcap_cap(market, monkeypatch):  # noqa: F811
    from app import config as app_config
    monkeypatch.setattr(app_config, "TARGET_PORTFOLIO_MAX", 3)
    monkeypatch.setattr(app_config, "MAX_MICROCAP", 1)
    universe.save("testu", [universe.UniverseMember(f"S{i}", f"Sector{i}",
                                                    "MICROCAP250" if i < 3 else "MIDSMALLCAP400")
                            for i in range(6)])
    _collapse_volumes()
    res = _run(position_weight_pct=20.0, rank_exit_threshold=2,
               capacity={"participation_pct": 1.0})
    c = res["config"]["capacity"]
    assert c["capped_sells"] > 0
    assert c["max_microcap_count"] <= 1
    assert c["max_positions_after_buys"] <= 3


# --- coverage of research paths with real behaviour (19 Dec 2026) -------------------

def test_research_vetoes_refuse_to_run_without_their_data_files(market, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(bt_config, "PLEDGE_DATA", tmp_path / "missing_pledges.csv")
    with pytest.raises(engine.BacktestError, match="No pledge data file"):
        _run(pledge_veto={"max_pct": 20})
    monkeypatch.setattr(bt_config, "STRUCTURAL_EVENTS", tmp_path / "missing_events.csv")
    with pytest.raises(engine.BacktestError, match="No structural-events file"):
        _run(pending_action_veto={"window_days": 30})


def test_a_buy_with_no_capacity_at_all_is_skipped_and_its_slot_stays_cash(market):  # noqa: F811
    """1e-6 % of ~Rs 50 Cr is ~Rs 5: less than one share, so nothing is bought."""
    res = _run(position_weight_pct=30.0, capacity={"participation_pct": 1e-6})
    c = res["config"]["capacity"]
    assert c["skipped_buys"] > 0 and c["partial_buys"] == 0
    assert c["unfilled_buy_pct"] == pytest.approx(100.0)
    assert not [t for t in res["trades"] if t["side"] == "buy"]
    assert any(w["entry_filtered"] for w in res["weeks"])


def _jump(sym, after, factor):
    df = price_store.load(f"{sym}.NS")
    df.loc[df.index >= after, ["open", "high", "low", "close"]] *= factor
    price_store.save(f"{sym}.NS", df)


def test_sip_reset_trims_a_holding_that_has_run_far_above_target(market):  # noqa: F811
    """Each name in turn jumps 60% in a different month, so the one that jumped
    outgrows the rest: on the next deposit, reset trims a holding worth more than
    target / band back to target."""
    for i, month in enumerate(["2022-02-08", "2022-03-08", "2022-04-08", "2022-05-10",
                               "2022-06-08", "2022-07-08"]):
        _jump(f"S{i}", month, 1.6)
    res = _run(position_weight_pct=30.0,
               contribution={"amount": 10_000, "topup": "reset", "band": 0.9})
    c = res["config"]["contribution"]
    assert c["reset_trims"] > 0
    assert any(t["reason"] == "sip_trim" and t["side"] == "sell" for t in res["trades"])


def test_sip_ranked_topups_only_add_to_names_inside_the_rank_limit(market):  # noqa: F811
    """rank_max = 1: only the week's top-ranked holding may be topped up."""
    res = _run(position_weight_pct=30.0,
               contribution={"amount": 300_000, "topup": "ranked", "rank_max": 1})
    every = _run(position_weight_pct=30.0,
                 contribution={"amount": 300_000, "topup": "below"})
    assert 0 < res["config"]["contribution"]["topup_buys"] < \
        every["config"]["contribution"]["topup_buys"]


def test_rebound_mode_switches_the_veto_off_after_a_deep_red_spell(market):  # noqa: F811
    """The index falls ~30% in March 2022 (RED under Supertrend), then recovers.
    Rebound mode must trigger once GREEN returns and switch the veto off for
    its weeks; the trigger records the spell's fall."""
    idx = price_store.load(market)
    crash = (idx.index >= "2022-03-01") & (idx.index < "2022-04-15")
    later = idx.index >= "2022-04-15"
    for col in ("open", "high", "low", "close"):
        idx.loc[crash, col] *= np.linspace(1.0, 0.7, crash.sum())
        idx.loc[later, col] *= np.linspace(0.75, 1.1, later.sum())
    price_store.save(market, idx)
    res = _run(filter_id="st_1_2_5", apply_technical_veto=True, benchmark_id=None,
               rebound_mode={"fall_pct": 10, "weeks": 4})
    c = res["config"]
    assert any(w["regime"] == "RED" for w in res["weeks"])
    assert c["rebound_triggers"] and c["rebound_triggers"][0]["spell_fall_pct"] <= -10
    assert 0 < c["rebound_weeks_veto_off"] <= 4


def test_a_stock_delisted_while_being_sold_leaves_the_sell_queue(market):  # noqa: F811
    """A stock's bars stop while its capped sale is still running: the delisting
    rule closes it in full, and the queue lets go of it."""
    _collapse_volumes()
    kw = dict(position_weight_pct=30.0, rank_exit_threshold=2, delist_after_days=10,
              capacity={"participation_pct": 1.0})
    first = _run(**kw)
    by_sym: dict[str, list[str]] = {}
    for tr in first["trades"]:
        if tr["side"] == "sell" and tr["date"] >= "2022-05-02":
            by_sym.setdefault(tr["symbol"], []).append(tr["date"])
    sym, dates = next((s, sorted(d)) for s, d in by_sym.items() if len(set(d)) >= 3)
    df = price_store.load(f"{sym}.NS")                 # its bars end mid-sale
    price_store.save(f"{sym}.NS", df[df.index <= dates[1]])
    res = _run(**kw)
    assert sym not in res["config"]["capacity"]["still_selling_at_end"]
    assert any(t["symbol"] == sym and t["reason"] == "delisted" for t in res["trades"])


def test_a_no_trade_day_is_skipped_during_a_multi_day_sale(market):  # noqa: F811
    """No valid open on Wed 15 Jun 2022: a capped sale in progress sells nothing that
    day and carries on the next."""
    _collapse_volumes()
    for i in range(6):
        df = price_store.load(f"S{i}.NS")
        df.loc["2022-06-15", "open"] = np.nan
        price_store.save(f"S{i}.NS", df)
    res = _run(position_weight_pct=30.0, rank_exit_threshold=2,
               capacity={"participation_pct": 1.0})
    assert res["config"]["capacity"]["capped_sells"] > 0
    assert not [t for t in res["trades"] if t["side"] == "sell" and t["date"] == "2022-06-15"]


def test_sip_topups_skip_a_holding_with_no_bar_on_the_deposit_monday(market):  # noqa: F811
    """Mon 7 Feb 2022 (after the first deposit, Fri 4 Feb) has no bar for any
    stock, as if trading were halted: neither a reset trim nor a top-up happens
    that day, and the run carries on."""
    for i in range(6):
        df = price_store.load(f"S{i}.NS")
        price_store.save(f"S{i}.NS", df.drop(pd.Timestamp("2022-02-07")))
    for mode in ("reset", "below"):
        res = _run(position_weight_pct=30.0,
                   contribution={"amount": 300_000, "topup": mode})
        assert not [t for t in res["trades"]
                    if t["date"] == "2022-02-07" and t["reason"].startswith("sip_")]
        assert res["config"]["contribution"]["deposits"] == 8


# --- CAP2: lower-lock proxy and CAP2b slippage step (20 Dec 2026) -------------------

def test_lower_lock_proxy_reads_only_the_day_and_the_previous_close():
    idx = pd.to_datetime(["2022-06-01", "2022-06-02"])
    def bars(high, low, close, vol=1000.0):
        return pd.DataFrame({"open": [100.0, high], "high": [101.0, high], "low": [99.0, low],
                             "close": [100.0, close], "volume": [1000.0, vol]}, index=idx)
    day = dt.date(2022, 6, 2)
    assert engine._lower_lock(bars(95, 95, 95), day)                 # locked below prior close
    assert not engine._lower_lock(bars(105, 105, 105), day)          # upper lock: sellers fine
    assert not engine._lower_lock(bars(97, 94, 95), day)             # traded through a range
    assert engine._lower_lock(bars(97, 94, 95, vol=0.0), day)        # no volume at all
    assert not engine._lower_lock(bars(95, 95, 95), dt.date(2022, 6, 3))   # no bar that day
    assert not engine._lower_lock(bars(95, 95, 95).iloc[1:], day)    # no previous close
    assert not engine._lower_lock(None, day)


def _lock_all(after="2022-06-01", days=8):
    """Every stock falls 5% a day locked (high = low = close) for `days` sessions,
    then trades normally from the locked level."""
    locked_dates = []
    for i in range(6):
        df = price_store.load(f"S{i}.NS")
        pos = int(np.searchsorted(df.index, pd.Timestamp(after)))
        if pos + days > len(df):                 # bars already cut short: leave it
            continue
        base = float(df["close"].iloc[pos - 1])
        last_orig = float(df["close"].iloc[pos + days - 1])
        for k in range(days):
            p = base * 0.95 ** (k + 1)
            df.iloc[pos + k, [df.columns.get_loc(c) for c in ("open", "high", "low", "close")]] = p
        later = df.index[pos + days:]
        df.loc[later, ["open", "high", "low", "close"]] *= base * 0.95 ** days / last_orig
        price_store.save(f"S{i}.NS", df)
        locked_dates = [d.date().isoformat() for d in df.index[pos:pos + days]]
    return locked_dates


def test_cap2_sells_nothing_on_a_locked_session_and_resumes_when_it_opens(market):  # noqa: F811
    locked = _lock_all()
    kw = dict(position_weight_pct=30.0)
    cap1 = _run(**kw, capacity={"participation_pct": 1.0})
    cap2 = _run(**kw, capacity={"participation_pct": 1.0, "lock_proxy": True})
    assert any(t["side"] == "sell" and t["date"] in locked for t in cap1["trades"])
    assert not any(t["side"] == "sell" and t["date"] in locked for t in cap2["trades"])
    c = cap2["config"]["capacity"]
    assert c["lock_sales"] > 0 and c["max_unlocked_sessions_lock"] >= 1
    first_open = (pd.Timestamp(locked[-1]) + pd.offsets.BDay(1)).date().isoformat()
    sold_after = [t for t in cap2["trades"] if t["side"] == "sell" and t["date"] >= first_open]
    assert sold_after and min(t["date"] for t in sold_after) == first_open
    for t in sold_after:                        # filled at the open less slippage, never the stop
        if t["date"] == first_open:
            bar = price_store.load(f"{t['symbol']}.NS").loc[first_open]
            assert t["price"] == pytest.approx(float(bar["open"]) * (1 - 25 / 10_000))
    locks = [x for x in c["slow_sells"] if x["proxy_sessions"]]
    assert locks and all(x["unlocked_sessions"] >= 1 for x in locks if x["done"])
    assert c["thin_sales"] == 0 and c["max_unlocked_sessions_thin"] == 0


def test_cap2b_cuts_the_price_of_each_later_selling_session(market):  # noqa: F811
    _collapse_volumes()
    kw = dict(position_weight_pct=30.0, rank_exit_threshold=2)
    flat = _run(**kw, capacity={"participation_pct": 1.0})
    stepped = _run(**kw, capacity={"participation_pct": 1.0, "slip_step_bps": 50})
    base = {(t["symbol"], t["date"]): t["price"] for t in flat["trades"] if t["side"] == "sell"}
    lower = [t for t in stepped["trades"] if t["side"] == "sell"
             and (t["symbol"], t["date"]) in base and t["price"] < base[(t["symbol"], t["date"])] - 1e-9]
    assert lower                                       # later sessions fill lower
    assert stepped["config"]["capacity"]["thin_sales"] > 0
    with pytest.raises(engine.BacktestError, match="slip_step_bps"):
        _run(capacity={"participation_pct": 1.0, "slip_step_bps": -1})


# --- TAIL1: full-size positions, lock proxy, per-exit log (20 Dec 2026) -------------

_TAIL = {"participation_pct": 100.0, "no_volume_cap": True, "exit_log": True}


def test_tail1_control_without_the_lock_matches_the_uncapped_backtest(market):  # noqa: F811
    """TAIL1-CTRL isolates the lock: with no volume cap and no proxy it must
    reproduce the ordinary (uncapped) run trade for trade."""
    plain = _run(position_weight_pct=30.0)
    ctrl = _run(position_weight_pct=30.0, capacity=dict(_TAIL))
    key = lambda r: [(t["date"], t["symbol"], t["side"], t["qty"], round(t["price"], 6))
                     for t in r["trades"]]
    assert key(ctrl) == key(plain)
    assert ctrl["metrics"]["end_equity"] == pytest.approx(plain["metrics"]["end_equity"])
    c = ctrl["config"]["capacity"]
    assert c["unfilled_buy_pct"] == 0 and c["capped_sells"] == 0
    sells = [t for t in ctrl["trades"] if t["side"] == "sell"]
    assert len(c["exit_log"]) == len(sells)                     # one record per exit
    assert all(e["done"] and e["proxy_sessions"] == 0 for e in c["exit_log"])


def test_tail1_logs_a_locked_stop_from_trigger_to_the_first_unlocked_open(market):  # noqa: F811
    locked = _lock_all()
    res = _run(position_weight_pct=30.0, capacity={**_TAIL, "lock_proxy": True})
    log = res["config"]["capacity"]["exit_log"]
    first_open = (pd.Timestamp(locked[-1]) + pd.offsets.BDay(1)).date().isoformat()
    stuck = [e for e in log if e["proxy_sessions"]]
    assert stuck and all(e["reason"] == "stop_hit" and e["proxy_on_trigger"] for e in stuck)
    for e in stuck:
        assert e["trigger_date"] in locked and e["exit_date"] == first_open
        bar = price_store.load(f"{e['symbol']}.NS").loc[first_open]
        assert e["exit_price"] == pytest.approx(float(bar["open"]) * (1 - 25 / 10_000))
        # Clarification 1: hit = (net proceeds - qty x trigger reference) / pre-exit equity.
        assert e["trigger_value"] == pytest.approx(e["qty"] * e["trigger_ref"], rel=1e-6)
        assert e["portfolio_hit_pct"] == pytest.approx(
            (e["proceeds"] - e["trigger_value"]) / e["equity_pre"] * 100, abs=1e-3)
        assert e["loss_after_trigger_pct"] < 0 and e["portfolio_hit_pct"] < 0   # no fill at the stop
        assert e["return_from_entry_pct"] == pytest.approx(
            (e["proceeds"] / e["basis"] - 1) * 100, abs=0.01)
    assert not any(e["reason"] == "regime_red" for e in log)     # X3-style: no RED exits


def test_tail1_records_delistings_and_sales_still_open_at_the_end(market):  # noqa: F811
    """A held name's bars stop mid-lock (delisted while selling); another lock runs
    past the end of the run (an open record, marked not done)."""
    kw = dict(position_weight_pct=30.0, delist_after_days=10,
              capacity={**_TAIL, "lock_proxy": True})
    locked = _lock_all()
    first = _run(**kw)
    e0 = next(e for e in first["config"]["capacity"]["exit_log"]
              if e["proxy_sessions"] and e["trigger_date"] < locked[-1])
    sym = e0["symbol"]
    df = price_store.load(f"{sym}.NS")
    price_store.save(f"{sym}.NS", df[df.index <= e0["trigger_date"]])   # bars end inside the lock
    res = _run(**kw)
    log = res["config"]["capacity"]["exit_log"]
    gone = [e for e in log if e["symbol"] == sym and e["delisted_while_selling"]]
    assert gone and gone[0]["reason"] == "stop_hit" and gone[0]["done"]
    _lock_all(after="2022-09-21", days=12)                     # runs past END (30 Sep)
    late = _run(**kw)["config"]["capacity"]["exit_log"]
    open_ = [e for e in late if not e["done"]]
    assert open_ and all(e["exit_date"] == END.isoformat() and e["proceeds"] == 0 for e in open_)


def test_tail1_logs_a_plain_delisting_under_its_own_reason(market):  # noqa: F811
    """Every name's bars stop on 15 Jun 2022 (no lock): the held ones are closed by
    the delisting rule and logged as 'delisted'."""
    for i in range(6):
        df = price_store.load(f"S{i}.NS")
        price_store.save(f"S{i}.NS", df[df.index <= "2022-06-15"])
    log = _run(position_weight_pct=30.0, delist_after_days=10,
               capacity=dict(_TAIL))["config"]["capacity"]["exit_log"]
    gone = [e for e in log if e["reason"] == "delisted"]
    assert gone and all(e["done"] and not e["delisted_while_selling"] for e in gone)


# --- DIV1: cash dividends (declared and approved 21 Dec 2026) ------------------------

def _div_file(monkeypatch, tmp_path, rows):
    p = tmp_path / "dividend_events.csv"
    pd.DataFrame([{"entity": s, "ex_date": d, "per_adj_share": a, "record_date": "-",
                   "status": st} for s, d, a, st in rows]).to_csv(p, index=False)
    monkeypatch.setattr(bt_config, "DIVIDEND_EVENTS", p)


def _held_at_close_before(res, sym, exd):
    return sum(t["qty"] if t["side"] == "buy" else -t["qty"]
               for t in res["trades"] if t["symbol"] == sym and t["date"] < exd)


def test_div1_credits_held_shares_as_a_receivable_paid_30_days_later(market, monkeypatch, tmp_path):  # noqa: F811
    exd = "2022-03-15"
    _div_file(monkeypatch, tmp_path, [(f"S{i}", exd, 10.0, "credited") for i in range(6)]
              + [("S0", "2022-04-12", 99.0, "invalid")])           # only 'credited' rows count
    base = _run(position_weight_pct=30.0, apply_tax=True)
    res = _run(position_weight_pct=30.0, apply_tax=True, dividends={"delay_days": 30})
    d = res["config"]["dividends"]
    held = {f"S{i}": _held_at_close_before(base, f"S{i}", exd) for i in range(6)}
    assert {a["symbol"]: a["qty"] for a in d["audit"]} == {s: q for s, q in held.items() if q > 0}
    for a in d["audit"]:
        assert a["gross"] == pytest.approx(a["qty"] * 10.0)
        assert a["tax"] == pytest.approx(0.3 * a["gross"]) and a["net"] == pytest.approx(0.7 * a["gross"])
        assert a["pay_date"] == "2022-04-14"
    net = d["net"]
    rows = {r["date"]: r for r in res["equity_curve"]}
    brow = {r["date"]: r for r in base["equity_curve"]}
    # The Friday after the ex-date: equity includes the receivable, cash doesn't.
    assert rows["2022-03-18"]["equity"] == pytest.approx(brow["2022-03-18"]["equity"] + net, abs=0.02)
    assert rows["2022-03-18"]["cash"] == pytest.approx(brow["2022-03-18"]["cash"], abs=0.01)
    # Paid at the first Friday mark on or after ex-date + 30 days, after that week's interest.
    assert rows["2022-04-08"]["cash"] == pytest.approx(brow["2022-04-08"]["cash"], abs=0.01)  # not yet
    assert rows["2022-04-15"]["cash"] > brow["2022-04-15"]["cash"] + 0.99 * net
    assert d["paid"] == pytest.approx(net) and d["receivable_at_end"] == pytest.approx(0.0)
    # Decisions never see dividends: every trade before the payment is identical.
    key = lambda r: [(t["date"], t["symbol"], t["side"], t["qty"]) for t in r["trades"]
                     if t["date"] < "2022-04-18"]
    assert key(res) == key(base)


def test_div1_never_changes_a_decision_when_the_cash_is_never_paid(market, monkeypatch, tmp_path):  # noqa: F811
    _div_file(monkeypatch, tmp_path, [(f"S{i}", f"2022-0{m}-15", 5.0, "credited")
                                      for i in range(6) for m in (3, 5, 7)])
    base = _run(position_weight_pct=30.0)
    res = _run(position_weight_pct=30.0, dividends={"delay_days": 100_000})
    key = lambda r: [(t["date"], t["symbol"], t["side"], t["qty"], round(t["price"], 6))
                     for t in r["trades"]]
    assert key(res) == key(base)                          # same trades, to the share
    d = res["config"]["dividends"]
    assert d["credited"] > 0 and d["paid"] == 0
    assert d["receivable_at_end"] == pytest.approx(d["net"])  # owed: counted in final equity
    assert res["metrics"]["end_equity"] == pytest.approx(base["metrics"]["end_equity"] + d["net"], rel=1e-9)


def test_div1_entitlement_follows_the_close_before_the_ex_date(market, monkeypatch, tmp_path):  # noqa: F811
    """A sale ON the ex-date keeps the dividend; a buy ON the ex-date doesn't get it."""
    base = _run(position_weight_pct=30.0, rank_exit_threshold=2)
    first_buy = min(t["date"] for t in base["trades"] if t["side"] == "buy")
    sale = next(t for t in base["trades"] if t["side"] == "sell")
    _div_file(monkeypatch, tmp_path, [(t["symbol"], first_buy, 1.0, "credited")
                                      for t in base["trades"] if t["date"] == first_buy]
              + [(sale["symbol"], sale["date"], 1.0, "credited")])
    res = _run(position_weight_pct=30.0, rank_exit_threshold=2,
               dividends={"delay_days": 0}, apply_tax=False)
    audit = res["config"]["dividends"]["audit"]
    assert not any(a["ex_date"] == first_buy and a["symbol"] != sale["symbol"] for a in audit) \
        or first_buy == sale["date"]
    got = [a for a in audit if a["symbol"] == sale["symbol"] and a["ex_date"] == sale["date"]]
    assert got and got[0]["qty"] == _held_at_close_before(base, sale["symbol"], sale["date"]) > 0
    assert got[0]["tax"] == 0                            # pre-tax run: no dividend tax
    assert got[0]["pay_date"] == sale["date"]            # delay 0: paid at that week's mark


def test_div1_only_filter_and_input_checks(market, monkeypatch, tmp_path):  # noqa: F811
    _div_file(monkeypatch, tmp_path, [(f"S{i}", "2022-03-15", 10.0, "credited") for i in range(6)])
    res = _run(position_weight_pct=30.0, dividends={"only": [["S0", "2022-03-15"]]})
    assert {a["symbol"] for a in res["config"]["dividends"]["audit"]} <= {"S0"}
    with pytest.raises(engine.BacktestError, match="delay_days"):
        _run(dividends={"delay_days": -1})
    monkeypatch.setattr(bt_config, "DIVIDEND_EVENTS", tmp_path / "missing.csv")
    with pytest.raises(engine.BacktestError, match="No dividend events file"):
        _run(dividends={})
