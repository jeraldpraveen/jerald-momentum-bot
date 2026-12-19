"""Part B — Stock Scoring service (the Jerald Score; replaces the Sigma Scanner Excel upload).

Resolve the chosen universe → fetch/cache per-stock prices → compute the Jerald
momentum score as-of the chosen date → apply eligibility (liquidity, listing age)
and the screener filters (sector, price range) → return the full ranking with
per-name eligibility flags. Never mutates the ledger; only computes.
"""

from __future__ import annotations

import datetime as dt
import logging

import numpy as np
import pandas as pd

from .. import config
from ..domain import scoring_formula
from ..domain.strategy import build_candidates as core_build_candidates
from ..domain.strategy.scoring import median_traded_value_cr
from ..integrations import constituents, stock_prices
from ..repositories import cycles_repository as repo  # noqa: F401  (parity w/ other services)
from ..repositories import ledger_repository as ledger
from ..schemas.common import StepStatus
from ..schemas.cycle import Cycle, StepId
from ..schemas.scanner import (
    PartBRunRequest,
    PriceIssue,
    ScannerCandidate,
    ScannerFilters,
    ScannerOutput,
)
from . import cycle_service

log = logging.getLogger(__name__)


def _resolve_universe(universe: config.UniverseOption) -> list[tuple[str, str, str]]:
    """Return [(ticker.NS, sector, company)] for a single universe."""
    if universe.source == "holdings":
        df = ledger.load_ledger()
        return [(f"{s}.NS", str(sec), "") for s, sec in zip(df["symbol"], df["sector"])]
    rows = constituents.fetch_constituents(universe.nse_key)
    return [(f"{r.symbol}.NS", str(r.sector), str(r.company)) for r in rows.itertuples()]


def _resolve_universes(universe_ids: list[str]) -> list[tuple[str, str, str]]:
    """Union of constituents across the selected universes, deduped by ticker."""
    seen: dict[str, tuple[str, str, str]] = {}
    for uid in universe_ids:
        for ticker, sector, company in _resolve_universe(config.get_universe_option(uid)):
            seen.setdefault(ticker, (ticker, sector, company))
    return list(seen.values())


def list_sectors(universe_ids: list[str]) -> list[str]:
    members = _resolve_universes(universe_ids or list(config.DEFAULT_UNIVERSE_IDS))
    return sorted({sec for _, sec, _ in members if sec and sec != "nan"})


def _build_candidates(
    universe_ids: list[str], compiled: scoring_formula.CompiledFormula, filters: ScannerFilters,
    now_ist: dt.datetime | None = None,
) -> tuple[list[ScannerCandidate], dt.date, dict[str, str], dt.date | None]:
    """Resolve the universe and fetch prices (I/O), then delegate the ranking.

    The ranking itself lives in `domain.strategy.scoring` so the backtest scores
    historical weeks with exactly this code. Also returns each ticker's price
    status and the market's latest session, for the live-data safety check.
    """
    members = _resolve_universes(universe_ids)
    prices, status, session = stock_prices.get_prices_checked(
        [t for t, _, _ in members], as_of=filters.as_of, now=now_ist)
    as_of = filters.as_of or dt.date.today()
    # The core judges price staleness against the as-of date, so it always gets
    # one — a blank date means "today", not "do not check".
    dated = filters.model_copy(update={"as_of": as_of})
    status["__last__"] = {t[:-3]: df.index[-1].date().isoformat() for t, df in prices.items()}
    return core_build_candidates(members, prices, compiled, dated), as_of, status, session


def config_problems(universe_ids: list[str], filters: ScannerFilters, as_of: dt.date,
                    week_end: str | None) -> list[str]:
    """Why a scan is outside the Rulebook setup (empty = ratified). The ranks
    drive the rank-50 exits and the top-15 buys, so they must come from the
    ratified universe with no screener filters, as of the cycle's Friday."""
    problems: list[str] = []
    ratified = set(config.RATIFIED_UNIVERSE_IDS)
    if set(universe_ids) != ratified:
        labels = " + ".join(config.get_universe_option(u).label for u in config.RATIFIED_UNIVERSE_IDS)
        problems.append(f"universe is not the ratified {labels}")
    if filters.sectors:
        problems.append("a sector filter is set")
    if filters.price_min is not None or filters.price_max is not None:
        problems.append("a price filter is set")
    if week_end and as_of.isoformat() < week_end:
        problems.append(f"as-of date {as_of.isoformat()} is before this cycle's Friday ({week_end})")
    return problems


def price_issues(candidates: list[ScannerCandidate], status: dict[str, str],
                 prices_last: dict[str, str], held: set[str], week_end: str | None,
                 session: dt.date | None) -> tuple[list[PriceIssue], bool]:
    """Blocking issues: a holding, or a name ranked inside the buy window, whose
    price is not a final, current close; plus the whole market's data ending
    before the cycle's Friday (no Friday bar yet — or Friday was a holiday)."""
    issues: list[PriceIssue] = []
    behind = bool(week_end and session and session.isoformat() < week_end)
    if behind:
        issues.append(PriceIssue(symbol="MARKET", status="session_behind",
                                 last_bar=session.isoformat()))
    by_sym = {c.symbol: c for c in candidates}
    # Scanned names only: a holding outside the universe is not priced here at
    # all — Step 3 reports it as dropped from the universe.
    scanned = {t[:-3] for t in status}
    names = sorted((held & scanned) | {c.symbol for c in candidates
                                       if c.rank is not None and c.rank <= config.VETO_RANK_WINDOW})
    for sym in names:
        st = status.get(f"{sym}.NS", stock_prices.MISSING)
        if st == stock_prices.FRESH:
            continue
        c = by_sym.get(sym)
        issues.append(PriceIssue(symbol=sym, status=st, last_bar=prices_last.get(sym),
                                 rank=c.rank if c else None, held=sym in held))
    return issues, behind


def run(body: PartBRunRequest, now_ist: dt.datetime | None = None) -> Cycle:
    """Execute Part B against the current cycle. Idempotent; failures land on the step."""
    now_ist = now_ist or dt.datetime.now(config.IST)
    cycle = cycle_service.get_current_cycle()
    cycle_service.require_open(cycle)
    if cycle.current_step != StepId.PART_B_SCANNER.value:
        from .errors import StepNotReady
        raise StepNotReady("Part B is available only after Part A advances (GREEN, or RED under X3).")

    # Spec v2.3: the live score is frozen. A different formula is refused here,
    # before anything is computed, rather than quietly ranking the week on an
    # untested score.
    if not scoring_formula.is_frozen(body.formula):
        from .errors import FormulaFrozen
        raise FormulaFrozen(
            "The live scoring formula is frozen (Spec v2.3) and cannot be changed in "
            "the Friday ritual. Try alternatives in the Backtest tab; adopting one is "
            "a Rulebook amendment.",
            frozen_formula=scoring_formula.FROZEN_FORMULA,
        )

    universe_ids = body.universe_ids or list(config.DEFAULT_UNIVERSE_IDS)
    formula = scoring_formula.FROZEN_FORMULA

    step = cycle.steps.part_b_scanner
    step.status = StepStatus.IN_PROGRESS
    step.started_at = now_ist
    step.error = None
    step.input = {"universe_ids": universe_ids, "formula": formula}

    try:
        options = [config.get_universe_option(uid) for uid in universe_ids]
        compiled = scoring_formula.compile_formula(formula)   # FormulaError -> step failed
        candidates, as_of, status, session = _build_candidates(
            universe_ids, compiled, body.filters, now_ist)
        held = set(ledger.held_symbols(ledger.load_ledger()))
        gate = cycle.steps.part_a_regime_gate.output
        last_bars = status.pop("__last__")
        issues, behind = price_issues(candidates, status, last_bars, held,
                                      gate.week_end if gate else None, session)
        problems = config_problems(universe_ids, body.filters, as_of,
                                   gate.week_end if gate else None)
        step.output = ScannerOutput(
            universe_ids=universe_ids,
            universe_label=" + ".join(o.label for o in options),
            as_of=as_of.isoformat(),
            formula=formula,
            filters=body.filters,
            total=len(candidates),
            eligible_count=sum(1 for c in candidates if c.eligible),
            candidates=candidates,
            price_session=session.isoformat() if session else None,
            session_behind=behind,
            price_issues=issues,
            universe_not_fresh=sum(1 for s in status.values() if s != stock_prices.FRESH),
            ratified_config=not problems,
            config_problems=problems,
        )
        step.status = StepStatus.DONE
    except Exception as exc:  # noqa: BLE001
        log.exception("Part B failed for cycle %s", cycle.cycle_id)
        step.status = StepStatus.FAILED
        step.output = None
        step.error = f"{type(exc).__name__}: {exc}"
    finally:
        step.completed_at = now_ist

    return cycle_service.touch_and_save(cycle, now_ist)
