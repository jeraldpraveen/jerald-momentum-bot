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


class VetoCase(BaseModel):
    """One veto episode: a name struck (first week of a run of weekly strikes)."""
    date: str                                # the Friday it was struck
    symbol: str
    rank: int
    step: str                                # fundamental | technical | risk_caps
    rules: list[str] = []                    # normalised, e.g. "NSE surveillance (ASM/GSM)"
    reasons: list[str] = []                  # as cited in the journal
    ret_4w: Optional[float] = None           # stop-adjusted, % (None = not yet 4 weeks)
    ret_13w: Optional[float] = None
    # Same week's SELECTED buys (the journal's Friday list, before Monday's funding
    # and fills), average, same rule. None unless EVERY selected buy is measurable.
    buys_ret_4w: Optional[float] = None
    buys_ret_13w: Optional[float] = None
    note: str = ""                           # e.g. the struck stock stopped trading


class VetoGroup(BaseModel):
    key: str                                 # "step: fundamental" or "rule: below 50-DMA"
    cases: int
    matured_4w: int = 0
    matured_13w: int = 0
    mean_ret_4w: Optional[float] = None
    mean_buys_ret_4w: Optional[float] = None
    mean_ret_13w: Optional[float] = None
    mean_buys_ret_13w: Optional[float] = None
    # Share of matured cases where the struck name did WORSE than that week's
    # selected buys, i.e. the veto helped (13 weeks; 4 weeks while 13 has none).
    helped_share: Optional[float] = None
    readable: bool = False                   # >= min_cases matured at 13 weeks


class VetoReview(BaseModel):
    cases: list[VetoCase] = []
    groups: list[VetoGroup] = []
    min_cases: int = 30
    basis: str = ("Forward record only. Each struck name is 'bought' at the Monday open after "
                  "its strike and compared with that week's SELECTED buys (the Friday list, "
                  "not necessarily funded or filled) over 4 and 13 weeks, "
                  "both stop-adjusted (a 20% fall counts as -20%). Charges, tax and later rank "
                  "exits are left out. Weekly strikes of the same name count once. A stock is "
                  "measured only on its own bars. A group means nothing until it has min_cases "
                  "matured cases. The cost or gain of buying a struck name later is not "
                  "measured.")


class ForwardReview(BaseModel):
    red_spells: list[SpellReview] = []
    fills: FillSummary = FillSummary()
    vetoes: VetoReview = VetoReview()
