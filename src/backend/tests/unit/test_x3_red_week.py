"""X3 RED week (Spec v2.6): raise stops, keep rank exits, buy nothing.

On a RED Friday under config.RED_ACTION = "tighten":
  * the gate proposes each holding's stop = max(old, close x 0.90), tick-rounded
    down, and writes it to the ledger only on advance (never lowered);
  * nothing is marked for sale because of the regime;
  * scan and the rank-50 audit still run; the buy steps are skipped;
  * the Monday plan lists the GTT modifications; the journal records them.
"""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from app import config
from app.integrations.market_data import WeeklyIndexData
from app.repositories import ledger_repository as ledger
from app.schemas.cycle import StepId
from app.schemas.common import StepStatus
from app.schemas.journal import JournalRunRequest
from app.schemas.phase3 import Phase3RunRequest
from app.schemas.scanner import PartBRunRequest
from app.services import (
    cycle_service,
    exit_flags_service,
    journal_service,
    phase3_service,
    regime_gate_service,
    scanner_service,
)
from tests import conftest
from tests.unit.test_journal_service import journal_paths  # noqa: F401
from tests.unit.test_scanner_service import _ohlcv, _patch_prices

FRIDAY = dt.date.today() - dt.timedelta(days=(dt.date.today().weekday() - 4) % 7)


@pytest.fixture
def x3(monkeypatch):
    monkeypatch.setattr(config, "RED_ACTION", "tighten")


def _red_index():
    closes = list(np.linspace(100, 200, 40)) + [150, 140, 130]
    idx = pd.date_range(end=FRIDAY, periods=len(closes), freq="W-FRI")
    c = np.asarray(closes, dtype=float)
    return WeeklyIndexData(weekly=pd.DataFrame(
        {"open": c, "high": c * 1.01, "low": c * 0.99, "close": c}, index=idx), source="test")


def _setup(monkeypatch, aaa_close=150.0, bbb_close=150.0, aaa_end=FRIDAY):
    """Seeded ledger (conftest `isolated`): AAA stop 80, BBB stop 160."""
    monkeypatch.setattr(regime_gate_service, "fetch_weekly_index_data", lambda *a, **k: _red_index())
    prices = {
        "AAA.NS": _ohlcv(np.linspace(100, aaa_close, 400), end=aaa_end),
        "BBB.NS": _ohlcv(np.linspace(100, bbb_close, 400), end=FRIDAY),
    }
    _patch_prices(monkeypatch, prices)
    monkeypatch.setattr(scanner_service, "_resolve_universes",
                        lambda ids: [("AAA.NS", "X", ""), ("BBB.NS", "Y", "")])


def _stops(path):
    df = pd.read_csv(path / "holdings_ledger.csv")
    return dict(zip(df["symbol"], df["stop_price"])), dict(zip(df["symbol"], df["status"]))


def test_live_default_red_action_is_x3():
    # conftest pins every other test to the old rule; the shipped config is X3.
    assert conftest.LIVE_RED_ACTION == "tighten"
    assert conftest.LIVE_RED_TIGHTEN_PCT == 10.0


def test_tightened_stop_is_ten_percent_below_rounded_down_to_tick():
    assert regime_gate_service.tightened_stop(150.0) == 135.0
    assert regime_gate_service.tightened_stop(101.37) == 91.2      # 91.233 -> 91.20
    assert regime_gate_service.tightened_stop(100.0) == 90.0


def test_red_preview_proposes_raises_and_writes_nothing(isolated, x3, monkeypatch, now_ist):
    _setup(monkeypatch)
    cycle_service.create_cycle(week_end=FRIDAY, now=now_ist)   # the data ends on FRIDAY
    out = regime_gate_service.run(now_ist=now_ist).steps.part_a_regime_gate.output

    assert out.regime == "RED" and out.red_action == "tighten"
    r = {x.symbol: x for x in out.stop_raises}
    assert r["AAA"].raised and r["AAA"].old_stop == 80 and r["AAA"].new_stop == 135.0
    assert not r["BBB"].raised and r["BBB"].new_stop == 160          # never lowered
    assert any("NO regime sells" in a for a in out.actions)
    assert not any("PENDING_EXIT" in a for a in out.actions)
    stops, status = _stops(isolated)
    assert stops == {"AAA": 80, "BBB": 160}                         # preview only
    assert set(status.values()) == {"ACTIVE"}


def test_red_advance_raises_stops_keeps_holdings_and_continues(isolated, x3, monkeypatch, now_ist):
    _setup(monkeypatch)
    cycle_service.create_cycle(week_end=FRIDAY, now=now_ist)   # the data ends on FRIDAY
    regime_gate_service.run(now_ist=now_ist)
    cyc = cycle_service.advance_part_a(now=now_ist)

    assert cyc.outcome is None
    assert cyc.current_step == StepId.PART_B_SCANNER.value
    stops, status = _stops(isolated)
    assert stops == {"AAA": 135.0, "BBB": 160}
    assert set(status.values()) == {"ACTIVE"}                       # nothing sold for RED


def test_a_stale_price_never_moves_a_stop(isolated, x3, monkeypatch, now_ist):
    _setup(monkeypatch, aaa_end=FRIDAY - dt.timedelta(days=3))
    cycle_service.create_cycle(week_end=FRIDAY, now=now_ist)   # the data ends on FRIDAY
    out = regime_gate_service.run(now_ist=now_ist).steps.part_a_regime_gate.output
    r = {x.symbol: x for x in out.stop_raises}
    assert not r["AAA"].raised and "NOT raised" in r["AAA"].note
    cycle_service.advance_part_a(now=now_ist)
    assert _stops(isolated)[0]["AAA"] == 80


def test_raise_stops_only_ever_raises():
    df = pd.DataFrame({"symbol": ["A", "B", "C"], "stop_price": [100.0, 100.0, None],
                       "status": ["ACTIVE", "ACTIVE", "ACTIVE"]})
    out, moved = ledger.raise_stops(df, {"A": 120.0, "B": 90.0, "C": 50.0})
    assert list(out["stop_price"]) == [120.0, 100.0, 50.0]
    assert moved == ["A", "C"]


def test_red_week_runs_audit_skips_buys_and_plans_gtt_changes(
        isolated, x3, journal_paths, monkeypatch, now_ist):
    _setup(monkeypatch)
    cycle_service.create_cycle(week_end=FRIDAY, now=now_ist)   # the data ends on FRIDAY
    regime_gate_service.run(now_ist=now_ist)
    cycle_service.advance_part_a(now=now_ist)
    scanner_service.run(PartBRunRequest(universe_ids=["holdings"]), now_ist=now_ist)
    cycle_service.advance_part_b(now=now_ist)
    exit_flags_service.run(now_ist=now_ist)
    cyc = cycle_service.advance_part_c(now=now_ist)

    assert cyc.current_step == StepId.PART_E_JOURNAL.value
    for sid in ("part_d_fundamental", "part_d_technical", "part_d_risk_caps"):
        assert getattr(cyc.steps, sid).status == StepStatus.SKIPPED

    cyc = journal_service.run(JournalRunRequest(stops_verified=True), now_ist=now_ist)
    entry = cyc.steps.part_e_journal.output.entry
    assert entry.regime == "RED" and entry.buys == []
    assert [r.symbol for r in entry.stop_raises] == ["AAA"]
    # The exit-all shadow (19 Dec 2026): every holding, valued at the Friday close.
    shadow = entry.shadow_exit_all
    assert shadow is not None and {h.symbol for h in shadow.holdings} == {"AAA", "BBB"}
    assert all(h.friday_close is not None for h in shadow.holdings)
    cycle_service.advance_part_e_journal(now=now_ist)

    plan = phase3_service.run(Phase3RunRequest(), now_ist=now_ist).steps.phase3_plan.output
    assert plan.buys == []
    assert [r.symbol for r in plan.stop_raises] == ["AAA"]
    text = "\n".join(plan.checklist)
    assert "MODIFY (do not cancel)" in text and "AAA: Rs 80.00 → Rs 135.00" in text


def test_old_rule_still_available(isolated, monkeypatch, now_ist):
    """RED_ACTION = "exit_all" (conftest default for other tests) sells everything."""
    _setup(monkeypatch)
    cycle_service.create_cycle(week_end=FRIDAY, now=now_ist)   # the data ends on FRIDAY
    regime_gate_service.run(now_ist=now_ist)
    cyc = cycle_service.advance_part_a(now=now_ist)
    assert cyc.outcome == "red_terminated"
    assert set(_stops(isolated)[1].values()) == {"PENDING_EXIT"}


def test_plan_stop_raises_handles_no_holdings_and_a_name_with_no_price(monkeypatch):
    assert regime_gate_service.plan_stop_raises(
        pd.DataFrame({"symbol": ["A"], "stop_price": [1.0], "status": ["EXITED"]}), FRIDAY) == []
    monkeypatch.setattr(regime_gate_service.stock_prices, "get_prices", lambda *a, **k: {})
    [r] = regime_gate_service.plan_stop_raises(
        pd.DataFrame({"symbol": ["A"], "stop_price": [80.0], "status": ["ACTIVE"]}), FRIDAY)
    assert not r.raised and r.old_stop == 80.0 and "no price data" in r.note


def test_the_monday_plan_warns_about_a_stop_that_could_not_be_raised(
        isolated, x3, journal_paths, monkeypatch, now_ist):
    _setup(monkeypatch, aaa_end=FRIDAY - dt.timedelta(days=3))         # AAA stale: not raised
    cycle_service.create_cycle(week_end=FRIDAY, now=now_ist)   # the data ends on FRIDAY
    regime_gate_service.run(now_ist=now_ist)
    cycle_service.advance_part_a(now=now_ist)
    scanner_service.run(PartBRunRequest(universe_ids=["holdings"]), now_ist=now_ist)
    cycle_service.advance_part_b(now=now_ist, accept_price_issues=["AAA"])
    exit_flags_service.run(now_ist=now_ist)
    cycle_service.advance_part_c(now=now_ist)
    journal_service.run(JournalRunRequest(stops_verified=True), now_ist=now_ist)
    cycle_service.advance_part_e_journal(now=now_ist)
    plan = phase3_service.run(Phase3RunRequest(), now_ist=now_ist).steps.phase3_plan.output
    assert any(w.startswith("AAA:") and "NOT raised" in w for w in plan.warnings)
