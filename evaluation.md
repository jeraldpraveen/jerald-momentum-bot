# Evaluation

Status of the strategy as an aggressive research strategy that is promising but not yet a dependable
wealth strategy. From here, success depends more on forward execution, data reliability and accepting
the drawdown than on further parameter optimisation.

**Freeze start: 19 December 2026.** From this date no rule is changed on the strength of another
2006–2026 backtest.

---

## Phase 1: Freeze and document

- [x] Confirm the active rules are frozen (checked against the code on 19 Dec 2026):

  | Rule | Frozen value | Where |
  |---|---|---|
  | Formula | `((60% × 6M perf) + (30% × 3M perf) + (10% × 1M perf)) / (3M vol + 1M vol)` | `src/backend/app/domain/scoring_formula.py` (`FROZEN_FORMULA`) |
  | Regime gate | NIFTY 500, Supertrend (1, 2.5) | `src/backend/app/config.py` (`DEFAULT_INDEX_ID`, `DEFAULT_FILTER_ID`) |
  | Buy window | Top 15 ranks | `config.py` `VETO_RANK_WINDOW = 15` |
  | Rank exit | Holding ranked above 50 at Friday close exits Monday | `config.py` `RANK_EXIT_THRESHOLD = 50` |
  | Entry stop | 20% below entry (entry × 0.80) | `phase3_service.py` `STOP_MULTIPLIER = 0.80` |
  | Portfolio size | Up to 10 names at ~10% each (Spec v2.8) | `config.py` `TARGET_PORTFOLIO_MAX = 10` |
  | Sector cap | 3 names per sector | `config.py` `MAX_PER_SECTOR = 3` |
  | Microcap cap | 4 microcap names | `config.py` `MAX_MICROCAP = 4` |
  | RED rule | X3: raise stops to 10% below Friday close, never lowered; no regime sells, no buys | `config.py` `RED_ACTION = "tighten"`, `RED_TIGHTEN_PCT = 10.0` |

- [x] Write today's date as the start of the freeze: **19 December 2026** (above).
- [x] Record the completed SIP1 A/B/C/D result (below).
- [ ] **Standing rule:** do not select a new rule from existing backtest results. Any new idea is
      declared in `research/honest_backtest_plan.md` *before* it is observed, and is judged on
      forward (post-freeze) data only.

### SIP1 result (completed 19 Dec 2026)

Setup: honest universe (`nse_dyn`, NSE prices, delisted names included), X3, 10 names at 10%, after
tax and costs. Start Rs 1,00,000, then Rs 1,00,000 on the first Friday of every month, 2007 to
2026-07-17. Total invested Rs 2.32 Cr. Averages over 5 start dates (S1–S5).

| Method | What it does | XIRR after exit tax | NAV CAGR (time-weighted) | NAV worst fall | Account worst fall (with deposits) | Avg idle cash | Capital at the end (after exit tax) | Verdict |
|---|---|---|---|---|---|---|---|---|
| **A** | No averaging: new money waits for new buys | **23.25%** | 19.49% | −55.9% | −29.5% | 39.4% | **Rs 31.93 Cr** | **Kept** |
| B | Top up every holding below 90% of target | 23.26% | 19.81% | −56.0% | −29.7% | 39.1% | Rs 31.98 Cr | Fail (+0.01, 1/5) |
| C | Top up only holdings ranked 1–15 | 23.30% | 19.72% | −56.6% | −30.3% | 39.2% | Rs 32.14 Cr | Fail (+0.05 vs +1.0 needed; deeper fall) |
| D | Trim above 111% and top up below 90% | 22.73% | 19.12% | −54.7% | −27.0% | 39.5% | Rs 29.99 Cr | Fail (−0.52, 0/5) |
| Index | Same SIP into MidSmall400 TRI | 15.89% | — | — | — | — | — | Comparison |

Caveats:
- The four Feb-2007 start dates behave as one for a SIP, so the test has ~2 independent starts, not 5.
- Capacity is not modelled. Late-year positions reach ~Rs 3 Cr each in small and micro caps, so the
  end-capital figures are overstated.
- The ~39% idle cash is the strategy itself: ~5% in GREEN weeks and ~83% in RED weeks, the same as
  the lump-sum baseline.

### Drawdown evaluation (SIP method A, start 2 Feb 2007, recorded 19 Dec 2026)

There are two measures, and they answer different questions:

- **Unit-NAV (portfolio) drawdown:** how much the strategy itself fell, with the effect of deposits
  removed. **This is the measure of strategy risk.**
- **Account drawdown:** the fall in the rupee statement. Deposits distort it: they hide losses but
  do not cancel them.

**Unit-NAV falls above 20%** (strategy risk; no rupee figures, which would mix in deposits):

| Peak → low | Fall | Recovered |
|---|---|---|
| Dec 2007 → Mar 2009 | **−56.8%** | Nov 2010 |
| Nov 2010 → May 2011 | −22.3% | Mar 2014 |
| Apr 2015 → Sep 2015 | −22.6% | Jul 2016 |
| Sep 2016 → Nov 2016 | −22.6% | Sep 2017 |
| Jan 2018 → Mar 2020 | −33.5% | Aug 2020 |
| Feb 2024 → Mar 2024 | −22.1% | Oct 2024 |

**Account falls above 10%** (what the statement shows, deposits included):

| Peak → low | Fall | Rs at peak → low | Recovered |
|---|---|---|---|
| Dec 2007 → Feb 2008 | −29.0% | 15.8 L → 11.2 L | Aug 2008 |
| Jan 2009 → Mar 2009 | −21.4% | 21.1 L → 16.6 L | May 2009 |
| Nov 2010 → Dec 2010 | −19.2% | 72.8 L → 58.9 L | Jan 2012 |
| Nov 2012 → Mar 2013 | −14.6% | 1.01 Cr → 86 L | Dec 2013 |
| Apr 2015 → Sep 2015 | −20.7% | 2.38 Cr → 1.89 Cr | Jul 2016 |
| Sep 2016 → Nov 2016 | −22.0% | 2.95 Cr → 2.30 Cr | Aug 2017 |
| Jan 2018 → Aug 2019 | **−29.6%** | 5.41 Cr → 3.81 Cr | Aug 2020 |
| Dec 2020 | −12.4% | 9.95 Cr → 8.72 Cr | Feb 2021 |
| Mar 2021 → Aug 2021 | −17.3% | 11.65 Cr → 9.63 Cr | Nov 2021 |
| Dec 2022 | −14.3% | 15.5 Cr → 13.2 Cr | Jun 2023 |
| Feb 2024 → Mar 2024 | −22.1% | 27.2 Cr → 21.2 Cr (−6 Cr) | Oct 2024 |
| Oct 2024 → Sep 2025 | −11.8% | 27.5 Cr → 24.3 Cr | Dec 2025 |
| Dec 2025 → Apr 2026 | −11.4% | 27.6 Cr → 24.5 Cr | May 2026 |

**What is convincing:**
- The unit NAV lost 56.8% in 2008. Deposits did not remove that risk; they only changed the visible
  account loss. From Dec 2007 to Mar 2009 the account *rose* (15.8 L → 16.6 L, with ~15 L deposited)
  while the portfolio fell 56.8%. That is contributions disguising the loss, not cancelling it.
- Account falls of 10% or more happened repeatedly: about every 1–2 years, with 20–30% every few years.
- At large capital the absolute losses are severe: about Rs 6 Cr in six weeks in 2024.
- Rs 1 L a month is ~0.37% of a Rs 27 Cr account. Replacing one 2024-sized fall would take ~60 months
  of deposits, so at that size the SIP gives no protection.
- Recovery in rupees is fast early on, because deposits are large next to the account, and slow
  later, because they become small.

**Suitability:**
- A monthly SIP improves the experience early on: it buys during the crash, shrinks the visible
  drawdown and shortens the recovery in rupees.
- It does not make the strategy less risky. Anyone entering near a peak without continuing deposits
  still takes roughly the full −55% to −60% portfolio loss.
- A ~20% CAGR is attractive only if all of these can genuinely be tolerated:
  - a −55% to −60% unit-NAV drawdown;
  - repeated −20% to −30% account drawdowns;
  - occasional multi-crore losses at large account sizes;
  - several years of uncertainty during a severe drawdown;
  - performance falling away as capital grows (capacity).

**Verdict:** this does not invalidate the CAGR, but it confirms the strategy is an **aggressive
concentration strategy**. **Drawdown tolerance, not CAGR, is the primary decision criterion**
(see Phase 4). Results above roughly Rs 1–5 Cr are simulations, not evidence of real-world
performance at that size (see Phase 5).

---

## Phase 2: Live data safety (done 19 Dec 2026, not yet used in a live ritual)

- [x] A price downloaded before 18:00 IST is never accepted as Friday's final close (moved from 15:45 on 19 Dec to match the ritual time)
      (`stock_prices.py`, `PRICE_FINAL_AFTER_IST` in `config.py`).
- [x] Each holding and top-15 name is marked fresh / provisional / stale / download_failed /
      missing. The market's latest session is read from the data itself, so no holiday calendar
      is needed. Step 2 refuses to advance (409 `price_data_not_final`) until the issues are fixed
      by a re-run, or every one is explicitly accepted (halted stock, market holiday).
- [x] Accepted price issues are kept on the cycle and written into the journal notes.
- [x] A symbol never appears as both a SELL and a BUY: every held name (ACTIVE + PENDING_EXIT) is
      excluded from new buys, and the Monday plan fails hard (`PlanConflict`) if one ever slips through.
- [x] Frontend: Step 2 shows "prices to <date> · final close ✓", or lists the issues with an
      explicit accept box; the proceed button stays disabled until they are accepted.
- [x] Tests: backend 990 passed, frontend 60 passed, frontend build OK. The three pinned
      "known weakness" tests now assert the fixes.
- [ ] First live use: the Friday 26 Dec 2026 ritual, started after 18:00 IST (Strategy.md Phase 2).

## Phase 3: Lock the live configuration

- [ ] The live ritual allows only the ratified index, filter and formula; alternatives only in a
      separate research mode.

## Phase 4: Decide the drawdown limit (owner's decision)

- [ ] Write down the worst fall I accept (e.g. −55%).
- [ ] If X3's −59.3% is beyond it, exit-all is the data's choice (it also won under H4).
- [ ] Each Friday, log what exit-all would have done alongside X3, through the next RED spell.

## Phase 5: Capacity

- [ ] Volume-capped fills (1–5% of daily traded value) from the NSE bhavcopies.
- [ ] Re-run at Rs 10 L, 50 L, 1 Cr, 5 Cr and along the SIP path.
- [ ] Set a maximum deployable capital; above it, stop adding or move to a larger-cap version.

## Phase 6: Forward record

- [ ] In the journal, record data problems, decision mistakes and execution slips separately.
- [ ] Record actual GTT stop fills and broker fill prices.
- [ ] Increase capital only after the live record includes at least one RED spell and live results
      roughly match the backtest.

## Later (data rebuilds; ask before any NSE collection)

- [ ] Real historical NSE index constituent lists (compare with `nse_dyn`).
- [ ] Industry classification by date.
- [ ] Corporate-event store with announcement timestamps.
- [ ] Move live ranking to NSE data (one source for live and research).
- [ ] Ledger changes as reversible events; reconcile screen when reopening a committed step.
- [ ] Stress: delisting at 25% / 50% loss, harsher stop fills, tax tracked per purchase lot,
      cash-in-transit delays.
