"""Point-in-time fundamentals: never visible before announcement, TTM maths."""
import datetime as dt

import pytest

from app.backtest import fundamentals_pit as fpit

HEAD = ("sym,q_end,visible,visible_estimated,std,fin,revenue,other_income,finance_costs,"
        "depreciation,pbt_pre_exc,exceptional,pbt,tax,pat,paid_up,face_value,shares,"
        "equity,borrowings,assets,cash\n")


def _row(q_end, visible, rev, pbt, fin_cost, pat, equity="", borrow=""):
    return (f"AAA,{q_end},{visible},0,1,0,{rev},,{fin_cost},,,,{pbt},,{pat},100,10,10,"
            f"{equity},{borrow},,\n")


@pytest.fixture
def pit(tmp_path):
    rows = [
        _row("2023-03-31", "2023-05-10", 100, 20, 5, 15),
        _row("2023-06-30", "2023-08-10", 100, 20, 5, 15),
        _row("2023-09-30", "2023-11-10", 100, 20, 5, 15, equity=400, borrow=200),
        _row("2023-12-31", "2024-02-10", 100, 20, 5, 15),
        _row("2024-03-31", "2024-05-10", 150, 40, 5, 30, equity=500, borrow=100),
    ]
    p = tmp_path / "q.csv"
    p.write_text(HEAD + "".join(rows), encoding="utf-8")
    return fpit.FundamentalsPIT(p)


def test_a_quarter_is_invisible_until_the_day_after_its_announcement(pit):
    on_day = pit.metrics("AAA", dt.date(2024, 5, 10))
    after = pit.metrics("AAA", dt.date(2024, 5, 11))
    assert on_day["q_end"] == dt.date(2023, 12, 31)       # Mar-2024 not yet public
    assert after["q_end"] == dt.date(2024, 3, 31)


def test_ttm_yoy_coverage_roe_de_pe(pit):
    m = pit.metrics("AAA", dt.date(2024, 6, 1), price=50.0)
    assert m["ttm_pat"] == pytest.approx(15 + 15 + 15 + 30)
    assert m["pat_yoy"] == pytest.approx((30 - 15) / 15)
    assert m["rev_yoy"] == pytest.approx(0.5)
    assert m["coverage"] == pytest.approx((100 + 20) / 20)   # (TTM PBT + finance) / finance
    assert m["roe"] == pytest.approx(75 / 500)
    assert m["de"] == pytest.approx(100 / 500)
    assert m["pe"] == pytest.approx(50 * 10 / 75)            # shares = 100 / 10


def test_without_four_consecutive_quarters_there_is_no_ttm(pit):
    m = pit.metrics("AAA", dt.date(2023, 12, 1))              # only 3 quarters public
    assert m["ttm_pat"] is None and m["coverage"] is None and m["pe"] is None


def test_stale_or_unknown_symbols_have_no_metrics(pit):
    assert pit.metrics("AAA", dt.date(2025, 6, 1)) is None   # last quarter > 200 days old
    assert pit.metrics("NOPE", dt.date(2024, 6, 1)) is None


def test_passes_needs_every_rule_and_lets_unknown_through(pit):
    m = pit.metrics("AAA", dt.date(2024, 6, 1), price=50.0)
    assert fpit.passes(m, {"min_roe": 0.10, "max_de": 0.5}) == (True, True)
    assert fpit.passes(m, {"min_roe": 0.20})[0] is False
    assert fpit.passes(None, {"min_roe": 0.20}) == (True, False)
    early = pit.metrics("AAA", dt.date(2023, 12, 1))
    assert fpit.passes(early, {"min_ttm_pat": 0}) == (True, False)
