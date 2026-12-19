"""Shared fixtures — isolate config paths to a tmp dir and seed a ledger."""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from app import config
from app.integrations.market_data import WeeklyIndexData

# The shipped RED rule (Spec v2.6: X3), captured before any test patches it.
LIVE_RED_ACTION = config.RED_ACTION
LIVE_RED_TIGHTEN_PCT = config.RED_TIGHTEN_PCT


@pytest.fixture(autouse=True)
def _pre_x3_red_rule(monkeypatch):
    """Tests written before v2.6 pin the old "sell everything on RED" flow; X3
    tests opt in by setting RED_ACTION = "tighten" (tests/unit/test_x3_red_week.py)."""
    monkeypatch.setattr(config, "RED_ACTION", "exit_all")


@pytest.fixture(autouse=True)
def _ritual_scans_the_holdings_universe(monkeypatch):
    """Ritual tests scan the 'holdings' universe (no NSE download). The live lock
    on Step 2 (19 Dec 2026) is pointed at it here; tests of the lock itself set
    RATIFIED_UNIVERSE_IDS back to the real default."""
    monkeypatch.setattr(config, "RATIFIED_UNIVERSE_IDS", ("holdings",))


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """Point every persistence path at a throwaway dir + seed 2 ACTIVE holdings."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "CYCLES_DIR", tmp_path / "cycles")
    monkeypatch.setattr(config, "CURRENT_CYCLE_FILE", tmp_path / "_current_cycle.json")
    monkeypatch.setattr(config, "HOLDINGS_LEDGER", tmp_path / "holdings_ledger.csv")
    monkeypatch.setattr(config, "MANUAL_DIR", tmp_path / "index_manual")

    pd.DataFrame(
        {
            "symbol": ["AAA", "BBB"], "qty": [10, 20], "entry_price": [100, 200],
            "entry_date": ["2026-06-01", "2026-06-08"], "stop_price": [80, 160],
            "sleeve": ["MIDSMALLCAP400", "MIDSMALLCAP400"], "sector": ["X", "Y"],
            "status": ["ACTIVE", "ACTIVE"], "exit_reason": ["", ""], "marked_on": ["", ""],
        }
    ).to_csv(tmp_path / "holdings_ledger.csv", index=False)
    return tmp_path


# The last candle is the Friday of the `now_ist` fixture (Mon 20 Jul 2026), so a
# gate run in a test judges the cycle's own week — since 19 Dec 2026 a gate on
# any other week cannot be advanced.
TEST_LAST_FRIDAY = "2026-07-17"


def make_weekly(closes, spread_pct=0.01, end=TEST_LAST_FRIDAY):
    closes = np.asarray(closes, dtype=float)
    return pd.DataFrame(
        {
            "open": closes,
            "high": closes * (1 + spread_pct),
            "low": closes * (1 - spread_pct),
            "close": closes,
        },
        index=pd.date_range(end=end, periods=len(closes), freq="W-FRI"),
    )


def green_data():
    return WeeklyIndexData(weekly=make_weekly(np.linspace(100, 200, 40)), source="test")


def red_data():
    closes = list(np.linspace(100, 200, 40)) + [150, 140, 130]
    return WeeklyIndexData(weekly=make_weekly(closes), source="test")


def recovery_data():
    closes = list(np.linspace(100, 200, 40)) + [150, 140, 130] + list(np.linspace(140, 230, 15))
    return WeeklyIndexData(weekly=make_weekly(closes), source="test")


@pytest.fixture
def now_ist():
    return dt.datetime(2026, 7, 20, 16, 0, tzinfo=config.IST)
