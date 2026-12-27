# Evaluation

Status of the strategy as an aggressive research strategy that is promising but not yet a dependable
wealth strategy. From here, success depends more on forward execution, data reliability and accepting
the drawdown than on further parameter optimisation.

**Freeze start: 19 December 2026.** From this date no rule is changed on the strength of another
2006–2026 backtest.

## Operating policy (adopted 27 December 2026)

Retrospective research has stopped. The strategy now runs forward, unchanged.

1. **Capital.**
   - The strategy's capital ceiling is **₹10 L** (provisional).
   - The monthly ₹1 L contribution to this strategy is **paused**.
   - Money above the ceiling, including gains that take the account past ₹10 L, is invested
     separately, not in this strategy.
   - Why: once volume limits apply, the capped SIP path returned 14.6% XIRR against the index SIP's
     15.8%.
2. **Shadow trading.**
   - Record every Friday exactly as it was carried out.
   - Promotion needs **12 valid consecutive weeks and at least one RED spell**. The earliest date is
     **12 Feb 2027** (counted from 27 Nov 2026), one week later for each missed Friday.
3. **Data.**
   - Run each ritual on final current prices.
   - Accept non-final data only as a documented exception.
   - *25 Dec 2026, a documented exception:* a market holiday. All prices were the final close of
     24 Dec, the last session; the "session_behind" flag on MARKET came only from the holiday. No
     re-run is needed.
4. **No rule changes.**
   - X3, 10 positions, the rank-50 exit, the 20% stop and all vetoes stay frozen (table below).
   - CAP1/CAP2 (capacity, lock), TAIL1, DIV1 (dividends), the CPR project and any large-cap work are
     never used to tune live rules.
   - For now: no code, no rule enhancement, no additional capital, no buy orders beyond what the
     rules produce. Only forward execution and journaling.
   - *Holdings above 10 (confirmed by the owner, 27 Dec 2026):* 11 names are held, bought before the
     10-name limit (Spec v2.8, 19 Dec). This is intended.
     - No forced sale.
     - No new buys until rank exits or stops bring the count below 10.
5. **On the first RED week:**
   - verify that the X3 stop raises (10% below Friday close, never lowered) are placed at the broker;
   - record the exit-all counterfactual (Forward review);
   - capture the actual broker fills, how the stops behaved, and the cash movements.
6. **Go/no-go review**, after 12 valid weeks plus one RED spell. Three questions only:
   - Did live execution match the planned decisions?
   - Were liquidity and stop behaviour manageable?
   - Can the owner tolerate a 7–9% single-position tail loss (TAIL1 worst real case −7.37%) and a
     drawdown of about 60% (X3 backtest −59.3%)?
7. **Enhancements.**
   - None to this strategy.
   - A larger-cap system, if pursued, would be a **separate declared project**.
   - Note: L1 (14 Dec 2026) found little edge for these rules on large caps: top-100 7.37% CAGR,
     top-200 13.72%. A new project would need a different method, declared in advance.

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
- [x] First live use: the Friday 25 Dec 2026 ritual (the date was given as 26 Dec by mistake;
      25 Dec was the Friday). It completed on 27 Dec with the journal written.
      - Market holiday: the latest prices were one session behind ("session_behind"), and this was
        accepted explicitly.
      - Pending-action strikes for SHREEJISPG and NAVINFLUOR were made by owner decision: their
        stock splits are pending, which isn't one of the 2.9.6 rules.
- **Shadow record, 27 Dec 2026:**
  - 5 consecutive journaled Fridays (27 Nov – 25 Dec), all GREEN.
  - The 13 Nov and 20 Nov cycles weren't recorded, so the 12-week count runs from 27 Nov. The
    earliest promotion is now **12 Feb 2027**, later for each missed Friday (Strategy.md says
    29 Jan 2027).
  - No RED spell yet.

## Phase 3: Lock the live configuration (done 19 Dec 2026)

- [x] Step 1 can be advanced only on NIFTY 500 + Supertrend (1, 2.5), judging the cycle's own
      week. Anything else is a research preview (409 `config_not_ratified`).
- [x] Step 2 can be advanced only on MidSmallcap 400 + Microcap 250, with no sector or price filter
      and an as-of date not before the cycle's Friday.
- [x] The screens lock these inputs unless "Research mode" is ticked. A preview shows why it
      cannot be advanced, and switching research mode off restores the ratified setup.
- [x] Tests: backend 998 passed; frontend 69 passed (new Step 1 panel tests); build OK.

## Phase 4: Drawdown limit and RED rule (owner's decision, 19 Dec 2026)

- [x] **RED rule: X3, with no worst-fall limit** (owner's decision, 19 Dec 2026; replaces the
      −55% limit set earlier the same day).
- **What this accepts:** X3's honest-backtest worst fall was **−59.3%** (2008), against exit-all's
  −53.3%; a future fall can be deeper than anything in the backtest. With no limit, no drawdown
  level triggers a change of rule.
- [x] The exit-all side-by-side record continues anyway, as evidence: each X3 RED Friday the journal
      logs what exit-all would have done; History → Forward review compares them per live RED spell.
- [ ] After each live RED spell, read the Forward review (information only; no rule change implied).
- **The Forward review is for observation only, not decision-grade** (reviewed 19 Dec 2026). Known limits:
  - capital-gains tax is excluded;
  - re-entry after the spell is excluded;
  - reference prices are Yahoo, not NSE;
  - parking yield for X3's sold holdings starts from the first Friday the name is missing from the
    journal, not the actual exit date.
  - "gap" and "incomplete" spells are never to be read as results.
- [ ] Optional later: an `exit_date` in the ledger, which would give the exact parking yield; NSE reference prices (→ #5).

## Phase 5: Capacity

- [x] Volume-capped fills (1–5% of daily traded value) from the NSE bhavcopies (CAP1 declared
      and reviewed 3 times before running).
- [x] Re-run at Rs 10 L, 50 L, 1 Cr, 5 Cr and along the SIP path (19 Dec 2026, 20 runs; results in
      research/honest_backtest_plan.md, "CAP1 results").
- [x] Set a maximum deployable capital. **Owner decision 27 Dec 2026: strategy capital stays at ₹10 L, and the
      monthly ₹1 L contribution is paused.** CAP1 result: **no capital passes the declared rule, not even
      ₹10 L.** ₹10 L failed only the 5-session sell gate (worst sale 22 sessions). ₹50 L and above
      fail clearly: at 1% participation, CAGR is 15.6 / 12.5 / 7.7 vs 19.96 at ₹10 L, unfilled buys
      29–65%, and a sale is still open at the end. The SIP path at 1% gives XIRR 14.6% vs 23.1% uncapped
      (index SIP 15.8%).
- [x] Find which sales took more than 5 sessions, and why (19 Dec 2026). ₹10 L: 3 in 19.5 years. Two are
      lower-circuit locks (HUBTOWN 2009, YAARI 2018, 6–7 sessions), and one is ordinary thin trading
      (INDOSTAR 2020, 22 sessions). None were suspensions or delistings. Modelled cost about ₹76k in total (directional: quantities estimated, lock fills optimistic).
      The BBOX "open at end" in larger runs is an end-of-data artifact.
- [x] CAP2 lower-circuit lock sensitivity (run 20 Dec 2026, 4 runs): **fails both verdicts in all runs**.
      HUBTOWN needed 6 unlocked sessions after its lock (N = 5); at 50 bps CAGR 16.51 < TRI + 3. Lower-lock
      cost about −1.1 CAGR points. Real tail cases: CASTEXTECH 2015 (50 locked days, −94%) and SHREEASHTA
      2010 (33 days, −83%). CAP1 still governs.
- [x] TAIL1 lower-lock tail risk of full-sized positions (run 21 Dec 2026). Locks cost 1.05–1.37 CAGR points.
      12 of 614 exits met a lock (4.4% of stops). Worst real single-position hit −7.37% of the portfolio
      (SHREEASHTA 2010), then −7.28% (CASTEXTECH 2015). The 20% stop is not a loss ceiling.
- [x] **Data artifact (found 21 Dec 2026):** cash dividends weren't credited, and the prices aren't dividend-adjusted.
      AURUM's ₹974 dividend (23 Dec 2020) showed as a −98% stop loss. DIV1 correction run 21 Dec 2026 (14 runs):
      - CAGR rises +0.5 to +1.0 points in every pair, and worst falls are unchanged.
      - The main X3 run goes 20.19 → 20.67. X3 still beats exit-all: 20.67 vs 19.23.
      - **CAP1 and CAP2 still fail** (CAP2 at 50 bps: 17.06 < 17.18).
      - The TAIL1 worst hit is unchanged (−7.37%).
      - SIP XIRR 23.87 vs index SIP 15.80. Both are dividend-inclusive, but the TRI's are gross and DIV1's net of
        30% tax.
      - DIV1 is the accounting basis from now on; the no-dividend runs stay as controls.
      - The uplift includes path effects: paid dividends fund later buys.
      - 17 large-dividend events are unverified (their ex-date gap is mixed with the market move). None is held in
        any run.
      - AURUM validated: the dividend offsets the booked "loss".
      - The AURUM-only run ends at +0.00 CAGR because a cash-deferral at the 95% fill line changed the path in Jan 2024.
      Details: `research/honest_backtest_plan.md`, DIV1 results.
- [x] Owner decision (27 Dec 2026): **keep strategy capital at ₹10 L and pause the monthly ₹1 L contribution.**
      No larger-cap version: the L1 test (14 Dec) found little edge on large caps (top-100 7.37% CAGR,
      top-200 13.72% with a 0.93 yearly correlation to the current system).
      - Basis: ₹10 L at 1% participation gives 20.43% CAGR (DIV1). The capped SIP path gave a 14.6% XIRR
        against the index SIP's 15.8%.
      - Still open: what to do when gains take the account above ₹10 L (withdraw the excess or let it grow).

## Phase 6: Forward record

- [x] The journal has three separate fields: data problems, decision mistakes, and execution slips
      (last Monday's orders). They are written into journal.jsonl and journal.md. (19 Dec 2026)
- [x] Fill quality is measured automatically from the ledger: buys and rank exits against the day's
      open, stops against the stop price, compared with the backtest's 0.25% slippage
      (History → Forward review). First reading, 19 Dec 2026: 12 buys averaged 0.38% above the open;
      1 sell 1.70% worse than its reference.
- [x] Veto tracking (19 Dec 2026), History → Forward review:
  - Each struck name, counted once per run of weekly strikes, is "bought" at the Monday open after
    its strike and compared with that week's SELECTED buys (the Friday list, not necessarily funded
    or filled on Monday) at 4 and 13 weeks. Both sides are cut at
    −20% (the stop).
  - Results are grouped by step and by rule (surveillance, pending action, 50-DMA, 20-DMA
    extension, RSI, caps, and the retired coverage and pledging checks).
  - "Veto helped" = the share of matured cases where the struck name did worse than the selected buys.
  - Each stock is measured only on its own bars. One that stops trading before the horizon is left
    unmeasured, with a note, never scored on its stale close (fixed 19 Dec after review).
  - A week's benchmark is complete or absent: if any selected buy can't be measured, that week has no
    benchmark and the case isn't judged. The case lists how many buys were missing. Such notes appear
    under "Not measured or incomplete" on the Forward review.
  - A group isn't read until it has 30 cases matured at 13 weeks.
  - First reading: 14 cases (13 fundamental, 1 microcap cap), none matured yet; the first 4-week
    readings come around 25 Dec 2026.
  - Not measured: the cost or gain of buying a struck name in a later week (e.g. ANANDRATHI,
    THELEELA and PVRINOX were struck, then bought later).
  - Left out: charges, tax and later rank exits. The vetoes stay frozen whatever early numbers
    show (#13).
- [ ] Optional later: compare against FILLED buys (ledger entries on the Monday after) rather than
      the Friday selection; a "delayed purchase" metric for struck names bought in a later week.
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

---

## Review checklist: 20 weak spots (external review, 19 Dec 2026)

Status as of 19 Dec 2026. "→ Phase n" points to where the work is tracked above.

**Recommended order:** (1) freeze parameters; (2) stale-data and final-close enforcement;
(3) no same-symbol SELL/BUY; (4) enforce the ratified live configuration; (5) cash, execution
and capacity modelling; (6) rebuild event and sector data; (7) forward shadow testing;
(8) reassess X3 only after a future RED spell. No parameter changes while live-reliability
issues remain open.

### Done
- [x] **6. Intraday cache could hold a provisional closing bar.** Bars downloaded before 18:00 IST
      are provisional; the rate limit can't carry them past 18:00; Step 2 shows
      "final close ✓" or blocks. → Phase 2
- [x] **7. A failed refresh silently returned stale prices.** Each symbol is now fresh / provisional /
      stale / download_failed / missing; Step 2 blocks on any holding or top-15 issue unless it is
      explicitly accepted, and the acceptance is journalled. → Phase 2
- [x] **18. The UI exposed research controls too freely.** Steps 1 and 2 advance only on the
      ratified setup (index, filter, the cycle's own week, universes, no screener filters, date);
      alternatives need research mode and are previews only. → Phase 3
- [x] **8. Pending-exit names could reappear as buys.** Every held symbol (ACTIVE + PENDING_EXIT)
      is excluded from buys; the Monday plan fails hard on a SELL/BUY conflict. → Phase 2

### In progress
- [ ] **1. Historical sample is exhausted** (182 trials; 2020–26 already seen).
  - [x] Parameters frozen from 19 Dec 2026. → Phase 1
  - [x] New ideas must be declared before observation (`research/honest_backtest_plan.md`).
  - [ ] Forward-only shadow period running (→ Phase 6). Adopt nothing on another 2006–2026 backtest alone.
### Open
- [ ] **2. X3 failed its own risk rule** (−59.3% vs exit-all −53.3%; exit-all also won under H4).
  - [x] Owner's decision: X3 with no worst-fall limit (19 Dec 2026). → Phase 4
  - [x] X3 and exit-all are still tracked side by side on every live RED spell, as information.
- [ ] **3. The honest universe is rebuilt, not historical NSE membership.** Get archived NSE index
      lists where possible; keep `nse_dyn` as a robustness test; label results "reconstructed
      universe"; compare the two separately. → Later
- [ ] **4. Sector classification is missing or inaccurate.** Point-in-time industry mapping from
      NSE/BSE; unknown sectors as a separate bucket for sensitivity only; the sector cap should
      fail visibly when a classification is uncertain. → Later
- [ ] **5. Live data (Yahoo) differs from backtest data (NSE bhavcopy).** One source for live and
      research ranking; reconciliation tests per source; block Friday advancement on an
      unexpected source or data age. → Later
- [ ] **9. Delisting assumptions are optimistic.** Scenarios: last close, −25%, −50%, zero, frozen
      for set periods; report loss sensitivity separately; write a live emergency procedure for
      a suspension or no bid. → Later (stress)
- [ ] **10. Monday-open execution is too ideal.** Volume-based capacity; cap participation at 1–5%
      of opening volume; opening-gap scenarios and partial fills; re-run at the real expected
      capital; compare planned with executable quantity. → Phase 5
- [ ] **11. Stop fills are approximate.** Intraday bars for candidates during the forward test;
      record actual broker stop status and fills; stress fills at stop / open / gap low / gap low
      plus extra slippage; a crash-week penalty. → Phase 6, Later (stress)
- [ ] **12. The corporate-action veto is only partly backtested.** Point-in-time event store with
      announcement timestamps; classify events by the written rules; require citation and
      completion date; backtest only events visible before Friday. → Later
- [ ] **13. The technical veto is unstable across periods.** Forward tracking built 19 Dec 2026
      (→ Phase 6); still to come: a large forward sample. Keep it frozen; don't remove or simplify
      it on historical results alone; record each veto's forward hit rate, affected returns and
      missed rebounds; re-evaluate only after a large forward sample. → Phase 6
- [ ] **14. The backtest tax model is simplified.** Baseline and stress tax models; the actual
      investor tax profile; tax lots tracked per purchase (top-ups); report pre-tax, current-tax
      and pessimistic-tax cases. → Later (stress)
- [ ] **15. "After tax" may still differ from practical returns.** Parking fund NAV and redemption
      timing; record real transfers during shadow operation; cash-in-transit days; actual, not
      intended, cash. → Later (stress), Phase 6
- [ ] **16. Little live proof** (3 journal weeks). Done 19 Dec: separate data / decision / execution
      fields in the journal, and automatic fill-quality measurement. Still to come: Complete the shadow ladder; keep every
      disagreement and execution deviation; separate decision, data and execution quality in the
      journal; a minimum sample including a RED period before adding capital. → Phase 6
- [ ] **17. Capacity beyond Rs 10 L is unproven.** Re-run at Rs 10 L, 50 L, 1 Cr and the expected
      maximum; volume participation and market impact; set a maximum deployable capital. → Phase 5
- [ ] **19. Reopening a cycle can leave committed ledger changes.** Ledger changes as reversible
      events; separate `ledger_version` and `cycle_version`; a rollback/reconcile screen when
      reopening a committed step. → Later
- [x] **20. Data privacy.** Owner's decision (19 Dec 2026): the ledger and journal stay in git
      because the GitHub repo is private; local backup verified (`BACKUP_DATA`). Revisit before the
      repo is ever shared or made public (see the .gitignore note).

---

## Test coverage (recorded 19 Dec 2026)

- **Backend 100%** (19 Dec 2026): 1,053 tests, 0 of 6,058 lines uncovered; not enforced in CI.
  Behaviour tests only. Four lines that could never run were deleted, not tested.
- **Bug found while closing the gaps:** the Renko research exit replayed a holding's earlier closes
  only in the zero-brick branch, so normal bricks restarted from the entry price every week (and a
  zero brick would have crashed). Fixed, with a test that fails without the fix. **The three
  logged Renko trials (T6A, T6B, T6C) were computed with the bug and are invalid.** Renko was
  rejected and stays frozen, so nothing live is affected.
- Frontend: only the files listed in `vite.config.ts` are gated at 100%; overall frontend
  coverage is about 29% (15 screens untested). Next: cover them screen by screen and add each
  to the gate.
- Frontend: the files listed in `vite.config.ts` are gated at 100% (enforced by `npm run test:coverage`).
- [x] Backend gaps closed with behaviour tests: research-knob validation and missing data files,
      SIP top-up, trim and skip edge cases, XIRR edges, re-entry limits, rebound mode in a real RED
      spell, capacity skips and sell-queue edges.
- [ ] Frontend coverage, screen by screen (owner's plan: later).
