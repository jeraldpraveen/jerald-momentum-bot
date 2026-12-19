"""Forward review (19 Dec 2026): X3 vs exit-all on live RED spells, and live
fill quality against the backtest's slippage assumption. Read-only."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class SpellHolding(BaseModel):
    symbol: str
    qty: Optional[int] = None
    exit_all_price: Optional[float] = None   # Monday open after the first RED Friday
    exit_all_date: Optional[str] = None
    exit_all_value: Optional[float] = None
    x3_state: str = ""                       # held | sold
    x3_price: Optional[float] = None         # close at the spell end, or the exit fill
    x3_value: Optional[float] = None
    note: str = ""


class SpellReview(BaseModel):
    start: str                               # first RED Friday
    end: Optional[str] = None                # first GREEN Friday after it; None = ongoing
    red_weeks: int
    status: str                              # closed | ongoing | gap
    complete: bool                           # every holding priced on both sides, no gap
    problem: str = ""                        # e.g. a missing journal week
    holdings: list[SpellHolding] = []
    exit_all_value: float = 0.0
    x3_value: float = 0.0
    x3_minus_exit_all: Optional[float] = None
    x3_minus_exit_all_pct: Optional[float] = None
    # Approximate net (both sides as cash at the spell end: sale costs and
    # after-tax parking yield; capital-gains tax and later re-entry left out).
    exit_all_net: Optional[float] = None
    x3_net: Optional[float] = None
    net_difference: Optional[float] = None
    net_difference_pct: Optional[float] = None
    basis: str = ("PROVISIONAL. Gross = market value at the two realisations. Net = sale costs "
                  "and after-tax parking yield included; capital-gains tax and re-entry timing "
                  "left out. Not decision-grade.")


class FillRow(BaseModel):
    symbol: str
    side: str                                # buy | sell
    date: Optional[str] = None
    fill: float
    reference: Optional[float] = None
    reference_kind: str = ""                 # open | stop
    reason: str = ""
    slippage_pct: Optional[float] = None     # + = worse than the reference
    charges_pct: Optional[float] = None


class FillSummary(BaseModel):
    rows: list[FillRow] = []
    buys: int = 0
    sells: int = 0
    mean_buy_slippage_pct: Optional[float] = None
    mean_sell_slippage_pct: Optional[float] = None
    unmeasured: int = 0
    backtest_slippage_pct: float = 0.25
    reference_source: str = ""
    enough_to_calibrate: bool = False
    min_for_calibration: int = 30


class ForwardReview(BaseModel):
    red_spells: list[SpellReview] = []
    fills: FillSummary = FillSummary()
