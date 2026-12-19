"""Forward review (19 Dec 2026): X3 vs exit-all per live RED spell, fill quality."""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from app.repositories import journal_repository
from app.schemas.journal import JournalEntry, JournalHolding, ShadowExitAll, ShadowHolding
from app.services import forward_review_service as fr


def _bars(start: str, opens, closes=None):
    idx = pd.bdate_range(start, periods=len(opens))
    closes = closes if closes is not None else opens
    return pd.DataFrame({"open": np.asarray(opens, float), "high": np.asarray(opens, float) + 1,
                         "low": np.asarray(opens, float) - 1, "close": np.asarray(closes, float),
                         "volume": 1e6}, index=idx)


def _row(date, regime, held, shadow=None):
    return JournalEntry(cycle_id=date, date=date, logged_at=f"{date} 18:30", regime=regime,
                        holdings=[JournalHolding(symbol=s, action="KEEP") for s in held],
                        shadow_exit_all=shadow)


def _ledger(rows):
    cols = ["symbol", "qty", "entry_price", "entry_date", "stop_price", "sleeve", "sector",
            "status", "exit_reason", "marked_on", "exit_price", "entry_charges", "exit_charges"]
    return pd.DataFrame([{c: r.get(c, "") for c in cols} for r in rows], columns=cols)


SHADOW = ShadowExitAll(holdings=[ShadowHolding(symbol="AAA", qty=10, friday_close=100, value=1000),
                                 ShadowHolding(symbol="BBB", qty=20, friday_close=50, value=1000)],
                       value_at_friday_close=2000)

# Fri 2 Oct 2026 RED (spell starts), Fri 9 Oct RED, Fri 16 Oct GREEN (spell ends).
PRICES = {
    "AAA.NS": _bars("2026-09-28", [100, 100, 100, 100, 100, 98, 97, 96, 95, 94, 93, 92, 91, 90, 89],
                    [100, 100, 100, 100, 100, 98, 97, 96, 95, 94, 93, 92, 91, 90, 110]),
    "BBB.NS": _bars("2026-09-28", [50] * 15),
}


def test_a_closed_spell_compares_x3_with_selling_everything_on_monday():
    entries = [_row("2026-10-16", "GREEN", ["AAA"]),             # most recent first
               _row("2026-10-09", "RED", ["AAA"]),
               _row("2026-10-02", "RED", ["AAA", "BBB"], SHADOW)]
    ledger_df = _ledger([
        {"symbol": "AAA", "qty": 10, "entry_date": "2026-09-01", "status": "ACTIVE"},
        {"symbol": "BBB", "qty": 20, "entry_date": "2026-09-01", "status": "EXITED",
         "exit_reason": "stop", "exit_price": 40, "stop_price": 42},
    ])
    [s] = fr.red_spells(entries, ledger_df, PRICES)

    assert (s.start, s.end, s.red_weeks, s.status, s.complete) == \
        ("2026-10-02", "2026-10-16", 2, "closed", True)
    aaa, bbb = s.holdings
    # Exit-all: Monday 5 Oct open. AAA 98, BBB 50.
    assert (aaa.exit_all_price, aaa.exit_all_date, bbb.exit_all_price) == (98.0, "2026-10-05", 50.0)
    # X3: AAA still held, valued at the GREEN Friday close (110); BBB stopped at 40.
    assert (aaa.x3_state, aaa.x3_price, bbb.x3_state, bbb.x3_price) == ("held", 110.0, "sold", 40.0)
    assert s.exit_all_value == 980 + 1000 and s.x3_value == 1100 + 800
    assert s.x3_minus_exit_all == -80.0
    assert s.x3_minus_exit_all_pct == pytest.approx((1900 / 1980 - 1) * 100, abs=0.01)

    # Net (approximate): both sides as cash on Fri 16 Oct.
    cost, y = 0.0055, 0.065 * 0.7
    grow = lambda amt, days: amt * (1 + y) ** (days / 365.25)          # noqa: E731
    ea_net = grow(1980 * (1 - cost), 11)                    # sold Mon 5 Oct
    x3_net = 1100 * (1 - cost) + grow(800 - 800 * 0.003, 7)  # BBB gone from the 9 Oct row
    assert s.exit_all_net == pytest.approx(ea_net, abs=0.02)
    assert s.x3_net == pytest.approx(x3_net, abs=0.02)
    assert s.net_difference == pytest.approx(x3_net - ea_net, abs=0.03)
    assert "PROVISIONAL" in s.basis and "capital-gains tax" in s.basis


def test_an_ongoing_spell_is_marked_and_a_missing_exit_price_makes_it_incomplete():
    entries = [_row("2026-10-09", "RED", ["AAA"]),
               _row("2026-10-02", "RED", ["AAA", "BBB"], SHADOW)]
    ledger_df = _ledger([{"symbol": "BBB", "qty": 20, "entry_date": "2026-09-01",
                          "status": "EXITED", "exit_reason": "stop"}])          # no exit price
    [s] = fr.red_spells(entries, ledger_df, PRICES)

    assert s.status == "ongoing" and s.end is None
    assert s.complete is False and s.x3_minus_exit_all is None
    assert "no exit price" in s.holdings[1].note


def test_an_ongoing_spell_takes_a_midweek_stop_from_the_ledger_at_once():
    """The last journal row still lists BBB, but the ledger says it was stopped
    out on Wednesday: an ongoing spell must value it at the fill, not the close."""
    entries = [_row("2026-10-02", "RED", ["AAA", "BBB"], SHADOW)]
    ledger_df = _ledger([
        {"symbol": "AAA", "qty": 10, "entry_date": "2026-09-01", "status": "ACTIVE"},
        {"symbol": "BBB", "qty": 20, "entry_date": "2026-09-01", "status": "EXITED",
         "exit_reason": "stop", "exit_price": 40},
    ])
    [s] = fr.red_spells(entries, ledger_df, PRICES, today=dt.date(2026, 10, 8))
    bbb = s.holdings[1]
    assert (s.status, bbb.x3_state, bbb.x3_price) == ("ongoing", "sold", 40.0)


def test_a_missing_journal_week_breaks_the_spell_and_is_reported():
    entries = [_row("2026-10-16", "GREEN", ["AAA"]),          # no row for 9 Oct
               _row("2026-10-02", "RED", ["AAA", "BBB"], SHADOW)]
    [s] = fr.red_spells(entries, _ledger([]), PRICES)
    assert s.status == "gap" and s.complete is False and s.net_difference is None
    assert "no row for the Friday after 2026-10-02" in s.problem


def test_red_rows_without_a_shadow_are_not_spells():
    """Pre-X3 RED weeks (exit-all was live) have nothing to compare."""
    assert fr.red_spells([_row("2026-10-02", "RED", ["AAA"])], _ledger([]), PRICES) == []


def test_fill_quality_measures_buys_against_the_open_and_stops_against_the_stop():
    ledger_df = _ledger([
        {"symbol": "AAA", "qty": 10, "entry_price": 101, "entry_date": "2026-10-05",
         "status": "ACTIVE", "entry_charges": 2.02},
        {"symbol": "BBB", "qty": 20, "entry_price": 50, "entry_date": "2026-09-28",
         "status": "EXITED", "exit_reason": "stop", "stop_price": 42, "exit_price": 40},
        {"symbol": "BBB", "qty": 20, "entry_price": 50, "entry_date": "2026-09-28",
         "status": "EXITED", "exit_reason": "rank_exit", "marked_on": "2026-10-02",
         "exit_price": 49.5},
    ])
    s = fr.fill_quality(ledger_df, PRICES)
    buy = next(r for r in s.rows if r.symbol == "AAA")
    assert (buy.reference, buy.slippage_pct, buy.charges_pct) == (98.0, pytest.approx(3.061, abs=1e-3), 0.2)
    stop = next(r for r in s.rows if r.side == "sell" and r.reference_kind == "stop")
    assert stop.slippage_pct == pytest.approx((1 - 40 / 42) * 100, abs=1e-3)
    rank = next(r for r in s.rows if r.side == "sell" and r.reference_kind == "open")
    assert (rank.reference, rank.date) == (50.0, "2026-10-05")     # Monday after it was marked
    assert rank.slippage_pct == pytest.approx(1.0, abs=1e-3)
    assert (s.buys, s.sells, s.backtest_slippage_pct) == (3, 2, 0.25)
    assert "Yahoo" in s.reference_source and s.enough_to_calibrate is False


def test_the_journal_row_carries_the_quality_notes_and_the_shadow(isolated, monkeypatch):  # noqa: F811
    from app import config
    monkeypatch.setattr(config, "JOURNAL_JSONL", isolated / "journal.jsonl")
    monkeypatch.setattr(config, "JOURNAL_MD", isolated / "journal.md")
    e = _row("2026-10-02", "RED", ["AAA", "BBB"], SHADOW)
    e.data_notes, e.execution_notes = "Yahoo late for BBB", "AAA filled 1% above open"
    journal_repository.append(e)

    md = (isolated / "journal.md").read_text(encoding="utf-8")
    assert "Exit-all shadow: would sell 2 (Rs 2,000 at Friday close)" in md
    assert "Data: Yahoo late for BBB" in md and "Execution: AAA filled 1% above open" in md
    assert journal_repository.read_entries()[0].shadow_exit_all.value_at_friday_close == 2000


def test_the_markdown_says_when_the_shadow_total_is_incomplete(isolated, monkeypatch):  # noqa: F811
    from app import config
    monkeypatch.setattr(config, "JOURNAL_JSONL", isolated / "journal.jsonl")
    monkeypatch.setattr(config, "JOURNAL_MD", isolated / "journal.md")
    shadow = ShadowExitAll(holdings=[ShadowHolding(symbol="AAA", qty=10, friday_close=100, value=1000),
                                     ShadowHolding(symbol="CCC", qty=5)],
                           value_at_friday_close=1000)
    journal_repository.append(_row("2026-10-02", "RED", ["AAA", "CCC"], shadow))
    md = (isolated / "journal.md").read_text(encoding="utf-8")
    assert "no Friday price for CCC, total incomplete" in md


def test_a_pending_exit_holding_gets_its_own_friday_close_in_the_shadow(isolated, monkeypatch):  # noqa: F811
    """Stop raises cover ACTIVE holdings only; a name queued for exit in an earlier
    week must still be priced, or the exit-all total silently leaves it out."""
    from types import SimpleNamespace
    from app.repositories import ledger_repository as ledger
    from app.schemas.regime_gate import StopRaise
    from app.services import journal_service
    df = ledger.load_ledger()                              # conftest seeds AAA and BBB
    df.loc[df["symbol"] == "BBB", "status"] = "PENDING_EXIT"
    df["qty"] = 10
    ledger.save_ledger(df)
    friday = dt.date(2026, 10, 2)
    bars = _bars("2026-09-28", [50, 50, 50, 50, 50])        # ends Fri 2 Oct
    monkeypatch.setattr(journal_service.stock_prices, "get_prices",
                        lambda tickers, as_of=None, today=None: {t: bars for t in tickers})
    gate = SimpleNamespace(regime="RED", red_action="tighten", week_end=friday.isoformat(),
                           stop_raises=[StopRaise(symbol="AAA", friday_close=120.0)])

    shadow = journal_service._shadow_exit_all(gate)
    by = {h.symbol: h for h in shadow.holdings}
    assert by["AAA"].friday_close == 120.0 and by["BBB"].friday_close == 50.0
    assert shadow.value_at_friday_close == 10 * 120 + 10 * 50


def test_small_helpers_handle_bad_dates_and_missing_bars():
    assert fr._date("not-a-date") is None and fr._date("") is None
    assert fr._open_after(None, dt.date(2026, 10, 1)) == (None, None)
    assert fr._open_after(PRICES["AAA.NS"], dt.date(2027, 1, 1)) == (None, None)   # nothing after
    assert fr._close_on_or_before(None, dt.date(2026, 10, 1)) is None
    assert fr._close_on_or_before(PRICES["AAA.NS"], dt.date(2026, 1, 1)) is None   # nothing before


def test_a_held_name_with_no_ledger_row_is_noted():
    entries = [_row("2026-10-09", "GREEN", ["AAA", "BBB"]),
               _row("2026-10-02", "RED", ["AAA", "BBB"], SHADOW)]
    [s] = fr.red_spells(entries, _ledger([]), PRICES)
    assert all(h.note == "no ledger row for this position" for h in s.holdings)


def test_review_reads_the_journal_ledger_and_prices_itself(isolated, monkeypatch):  # noqa: F811
    from app import config
    monkeypatch.setattr(config, "JOURNAL_JSONL", isolated / "journal.jsonl")
    monkeypatch.setattr(config, "JOURNAL_MD", isolated / "journal.md")
    journal_repository.append(_row("2026-10-02", "RED", ["AAA", "BBB"], SHADOW))
    monkeypatch.setattr(fr.stock_prices, "get_prices", lambda tickers, **k: PRICES)
    out = fr.review()
    assert [s.start for s in out.red_spells] == ["2026-10-02"]
    assert out.fills.backtest_slippage_pct == 0.25


# --- veto tracking ---------------------------------------------------------------

from app.schemas.journal import JournalBuy, JournalStrikeout  # noqa: E402


def _week(date, buys, strikes):
    return JournalEntry(cycle_id=date, date=date, logged_at=f"{date} 18:30", regime="GREEN",
                        buys=[JournalBuy(symbol=b, rank=9) for b in buys],
                        strikeouts=[JournalStrikeout(symbol=s, rank=r, step=st, reasons=rs)
                                    for s, r, st, rs in strikes])


def _daily(start, n, f):
    """n business days from `start`; f(i) -> (open, low, close)."""
    idx = pd.bdate_range(start, periods=n)
    o, lo, c = zip(*(f(i) for i in range(n)))
    return pd.DataFrame({"open": o, "high": np.maximum(o, c), "low": lo, "close": c,
                         "volume": 1e6}, index=idx)


VETO_PRICES = {
    # Struck name: flat 100, then +30% by week 4 and holds it (the veto cost money).
    "WIN.NS": _daily("2026-10-05", 80, lambda i: (100.0, 99.0, 100.0 + min(i, 20) * 1.5)),
    # Struck name that crashes 25% in week 2: the stop caps it at -20% (the veto helped).
    "CRASH.NS": _daily("2026-10-05", 80, lambda i: (100.0, 75.0 if i == 7 else 99.0,
                                                    75.0 if i >= 7 else 100.0)),
    # The week's actual buy: +10% and holds.
    "BUY.NS": _daily("2026-10-05", 80, lambda i: (100.0, 99.0, 100.0 + min(i, 10))),
}


def test_rules_are_named_by_keyword_not_by_their_numbers():
    assert fr._rules(["under NSE ASM (Stage I)", "price 90 below 50-DMA 95",
                      "35.0% above 20-DMA > 30.0%", "RSI 85 > 82", "microcap_cap",
                      "something new"]) == [
        "NSE surveillance (ASM/GSM)", "below 50-DMA", "over-extended vs 20-DMA",
        "RSI too high", "microcap cap", "something new"]


def test_a_struck_name_is_bought_on_monday_and_stop_adjusted():
    df = VETO_PRICES["CRASH.NS"]
    assert fr._stop_adjusted(df, dt.date(2026, 10, 2), 4) == -20.0
    win = fr._stop_adjusted(VETO_PRICES["WIN.NS"], dt.date(2026, 10, 2), 4)
    assert win == pytest.approx(28.5, abs=0.01)    # 30 Oct close 128.5 / Monday open 100
    assert fr._stop_adjusted(df, dt.date(2026, 10, 2), 52) is None   # not yet matured
    assert fr._stop_adjusted(None, dt.date(2026, 10, 2), 4) is None


def test_repeated_weekly_strikes_count_once_and_are_compared_with_that_weeks_buys():
    entries = [  # most recent first
        _week("2026-10-09", ["X"], [("WIN", 2, "fundamental", ["under NSE ASM (Stage I)"])]),
        _week("2026-10-02", ["BUY"], [("WIN", 1, "fundamental", ["under NSE ASM (Stage I)"]),
                                      ("CRASH", 3, "technical", ["price 90 below 50-DMA 95"])]),
    ]
    v = fr.veto_review(entries, VETO_PRICES)
    assert [(c.date, c.symbol) for c in v.cases] == [("2026-10-02", "WIN"), ("2026-10-02", "CRASH")]
    win = v.cases[0]
    assert win.rules == ["NSE surveillance (ASM/GSM)"]
    assert win.ret_4w == pytest.approx(28.5, abs=0.01) and win.buys_ret_4w == pytest.approx(10.0, abs=0.01)
    assert win.ret_13w == pytest.approx(30.0, abs=0.01)        # 80 bars cover 13 weeks

    g = {x.key: x for x in v.groups}
    assert g["step: fundamental"].helped_share == 0.0          # WIN beat the buy: veto cost
    assert g["step: technical"].helped_share == 1.0            # CRASH lost to the buy: veto helped
    assert g["rule: below 50-DMA"].mean_ret_4w == -20.0
    assert not any(x.readable for x in v.groups)               # far below 30 matured cases
    assert [x.key for x in v.groups][:2] == ["step: fundamental", "step: technical"]


def test_a_name_struck_again_after_a_gap_is_a_new_case():
    entries = [_week("2026-10-16", [], [("WIN", 1, "fundamental", ["pledging 30% > 20%"])]),
               _week("2026-10-02", [], [("WIN", 1, "fundamental", ["pledging 30% > 20%"])])]
    assert len(fr.veto_review(entries, VETO_PRICES).cases) == 2


def test_no_strikes_means_an_empty_review():
    assert fr.veto_review([_week("2026-10-02", ["BUY"], [])], VETO_PRICES).cases == []


def test_a_struck_name_that_stops_trading_is_not_measured():
    """A suspension: no bar between the Monday after the strike and the horizon."""
    halted = _daily("2026-11-16", 20, lambda i: (100.0, 99.0, 100.0))       # resumes 6 weeks later
    assert fr._stop_adjusted(halted, dt.date(2026, 10, 2), 4) is None


def test_the_live_veto_review_fetches_its_own_prices(monkeypatch):
    monkeypatch.setattr(fr.stock_prices, "get_prices", lambda tickers, **k: VETO_PRICES)
    entries = [_week("2026-10-02", ["BUY"], [("WIN", 1, "fundamental", ["RSI 90 > 82"])])]
    [c] = fr.veto_review(entries).cases
    assert c.rules == ["RSI too high"] and c.ret_4w is not None



def test_a_stock_that_stops_trading_mid_horizon_is_not_matured_on_its_stale_close():
    """The reviewer's case: bars end 16 Oct, the 4-week horizon is 30 Oct, while
    other stocks' data run on. It must be unmeasured and say why, not 0%."""
    stale = _daily("2026-10-05", 10, lambda i: (100.0, 99.0, 100.0))         # ends Fri 16 Oct
    assert fr._stop_adjusted(stale, dt.date(2026, 10, 2), 4) is None
    prices = {**VETO_PRICES, "STALE.NS": stale}
    entries = [_week("2026-10-02", ["BUY"], [("STALE", 1, "technical", ["RSI 90 > 82"])])]
    [c] = fr.veto_review(entries, prices).cases
    assert c.ret_4w is None and c.ret_13w is None
    assert c.note.startswith("no price after 2026-10-16")
    g = {x.key: x for x in fr.veto_review(entries, prices).groups}
    assert g["step: technical"].matured_4w == 0 and g["step: technical"].helped_share is None


def test_a_case_not_yet_due_carries_no_note():
    young = _daily("2026-10-05", 10, lambda i: (100.0, 99.0, 100.0))
    entries = [_week("2026-10-02", [], [("YOUNG", 1, "technical", ["RSI 90 > 82"])])]
    [c] = fr.veto_review(entries, {"YOUNG.NS": young}).cases      # nothing reaches 30 Oct yet
    assert c.ret_4w is None and c.note == ""


def test_a_week_whose_selected_buys_cannot_all_be_measured_has_no_benchmark():
    """No silent averaging over the survivors: one unmeasurable selected buy
    leaves the week without a benchmark, and the case says so."""
    stale = _daily("2026-10-05", 10, lambda i: (100.0, 99.0, 100.0))         # ends 16 Oct
    prices = {**VETO_PRICES, "GONE.NS": stale}
    entries = [_week("2026-10-02", ["BUY", "GONE"],
                     [("WIN", 1, "fundamental", ["under NSE ASM (Stage I)"])])]
    [c] = fr.veto_review(entries, prices).cases
    assert c.ret_4w is not None and c.buys_ret_4w is None and c.buys_ret_13w is None
    assert "benchmark incomplete at 4w: 1 of 2 selected buys not measurable" in c.note
    g = {x.key: x for x in fr.veto_review(entries, prices).groups}
    assert g["step: fundamental"].matured_4w == 0                 # not judged


def test_a_week_with_no_selected_buys_says_there_is_nothing_to_compare():
    entries = [_week("2026-10-02", [], [("WIN", 1, "fundamental", ["under NSE ASM (Stage I)"])])]
    [c] = fr.veto_review(entries, VETO_PRICES).cases
    assert c.buys_ret_4w is None and c.note == "no selected buys that week — nothing to compare with"
