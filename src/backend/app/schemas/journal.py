"""Part E / Step-7 — Journal finalize schemas (Spec v2.2 §2.11).

The journal row records: date, regime, holding ranks, exits, strike-outs with
cited reasons, unfilled slots, and stops verified (Y/N).

Everything except "stops verified" is compiled automatically from the earlier
steps. A RED week still produces an entry — the record of going to cash matters
as much as the record of a trade.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

from .regime_gate import StopRaise


class JournalHolding(BaseModel):
    symbol: str
    rank: Optional[int] = None       # None = no longer in the scanned universe
    action: str                      # KEEP | EXIT
    reason: str = ""


class JournalBuy(BaseModel):
    symbol: str
    rank: int
    sector: str = ""
    weight_pct: float = 10.0


class JournalStrikeout(BaseModel):
    symbol: str
    rank: int
    step: str                        # fundamental | technical | risk_caps
    reasons: list[str] = []          # cited reasons


class ShadowHolding(BaseModel):
    symbol: str
    qty: Optional[int] = None
    friday_close: Optional[float] = None
    value: Optional[float] = None    # qty x Friday close


class ShadowExitAll(BaseModel):
    """X3 RED weeks (19 Dec 2026): what the pre-v2.6 rule would have done —
    sell every holding at Monday's open. Logged so X3 and exit-all can be
    compared on live RED spells (see forward_review_service)."""

    holdings: list[ShadowHolding] = []
    value_at_friday_close: float = 0.0
    note: str = ""


class JournalRunRequest(BaseModel):
    stops_verified: Optional[bool] = None   # Y/N — the one manual field
    notes: str = ""
    # Forward-record quality (19 Dec 2026): keep the three kinds apart.
    data_notes: str = ""             # wrong / late / missing data this week
    decision_notes: str = ""         # a rule misapplied or a judgement call
    execution_notes: str = ""        # last Monday's orders: slips, partial fills, misses


class JournalEntry(BaseModel):
    """One durable weekly row. Appended to journal.jsonl / journal.md on advance."""

    cycle_id: str
    date: str                        # the evaluated Friday (week end)
    logged_at: str

    regime: str                      # GREEN | RED
    regime_detail: str = ""          # e.g. "Supertrend (1, 2.5) on NIFTY 50"

    holdings: list[JournalHolding] = []
    exits: list[str] = []
    buys: list[JournalBuy] = []
    strikeouts: list[JournalStrikeout] = []

    unfilled_slots: int = 0
    final_portfolio_size: int = 0
    stops_verified: Optional[bool] = None
    notes: str = ""
    stop_raises: list[StopRaise] = []    # X3 RED weeks: stops raised that Friday
    data_notes: str = ""
    decision_notes: str = ""
    execution_notes: str = ""
    shadow_exit_all: Optional[ShadowExitAll] = None   # X3 RED weeks only


class JournalOutput(BaseModel):
    entry: JournalEntry
    committed: bool = False          # True once written to the journal file
    actions: list[str] = []
