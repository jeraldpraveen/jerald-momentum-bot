# Master Momentum Specification (v2.8)
**Pure momentum stock trading system — architecture pipeline**
Status: CONFIRMED FOR CODING | Governing policy: Rulebook v1.1 | Amended: December 2026

## Amendment Log (v2.7 -> v2.8) — ordered by the owner, 18 December 2026
1. TARGET PORTFOLIO = UP TO 10 NAMES (was 8-12). Each name stays ~10% of total strategy
   capital, so 10 full positions use 100%; the old 12-name ceiling asked for 120% and
   was never reachable in the backtest (the 20.19% honest run held 7-10 names, never
   more). Trial N1 (research/honest_backtest_plan.md, 2007-02 to 2026-07, X3, after tax):
   ~10 names at 10% made 20.19%; 8 names at 12.5% 18.87%; 12 names at 8.33% 17.87%.
   (N1's 15-name figure was void: it was capped at 12 slots.) Trial N2 confirmed it over
   5 start dates (2007-02-02/09/16/23, 2008-01-04), slot cap = size: average CAGR
   6 names 18.59%, 8 names 19.24%, 10 names 19.68%, 12 names 17.74%, 15 names 16.60%;
   no size passed the declared rule to replace 10, and 15 lost to 10 in 5 of 5 start
   dates. Caveat: 10's lead over 8 comes entirely from Feb-Dec 2007 (10: 78.6%, 8: 43.4%).
   Measured from 2008 to 2026-07, 8 matched or beat 10 in all 5 start dates (17.65-19.31%
   vs 17.28-18.29%), with a ~2-point shallower average worst fall. Read 8 vs 10 as a tie;
   10 is kept because it passed the declared rule, not because it is clearly better.
   Open slots = 10 minus survivors. A portfolio already above
   10 is NOT trimmed: no new buys until rank exits bring it below 10. Takes effect from
   the 2026-12-18 Friday.
2. RITUAL TIMING = AFTER 18:00 IST (was 15:30-17:00), ordered by the owner 19 December 2026,
   with the live-data safety checks (evaluation.md, Phase 2): Step 2 will not advance on a
   provisional, stale or missing price for a holding or top-15 name unless each one is
   explicitly accepted and recorded in the journal; no symbol may be both sold and bought on
   the same Monday. Takes effect from the 2026-12-26 Friday.

## Amendment Log (v2.6 -> v2.7) — ordered by the owner, 11 December 2026
1. VETO CHECK 1 RETIRED AS A STRIKE. "Promoter pledging > 20%" no longer strikes or
   flags; an entered figure is shown as information only, for the owner's judgement
   on extreme cases. Evidence: the survivorship-free honest backtest (NSE prices,
   point-in-time universe, delisted stocks included) with NSE shareholding-pattern
   filings, each used only from its broadcast time (1,317 filings, 560 stocks, all
   parsed), July 2018 to July 2026 under X3 (trial P1, research/honest_backtest_plan.md).
   The > 20% veto cut CAGR from 27.68% to 22.31% and deepened the worst fall from
   -22.1% to -30.2%, with 72 distinct names struck. The pass rule, declared before the
   data was parsed, removed the check if it cost at least 1 point with no drawdown
   improvement and at least 20 strikes. Limit: filings start in 2018, so 2008-type
   pledge collapses could not be tested. The check numbering is unchanged; check 1 is
   marked retired. Takes effect from the 2026-12-11 Friday.
2. X3 KEPT BY THE OWNER'S DECISION, KNOWING ITS COST. On the honest backtest
   (2007-02 to 2026-07, after tax) X3 made 20.19% a year against 18.58% for "sell
   everything", but its worst fall was -59.3% against -53.3% (2008), which failed the
   declared 5-point limit (pass rule A), and with unknown sectors pooled (H4) it made
   less (20.81% vs 21.50%). The owner accepted the deeper crash fall for the higher
   return. Plan position sizes and capital for a fall of about -55% to -60% in a
   2008-type crash.
3. CHECK 6 KEPT. The structured part (schemes, demergers, rights from NSE's list,
   trial P2) struck 13-29 buys with no measurable effect: inconclusive, kept.
4. THE TECHNICAL VETO STAYS IN FULL (V1, V2 under X3; not yet re-tested on the
   honest universe).

## Amendment Log (v2.5 -> v2.6) — ordered by the owner, 9 December 2026
1. VETO CHECK 2 RETIRED. "Interest coverage < 2 (non-financials)" no longer strikes
   or flags. Evidence: point-in-time backtests on NSE XBRL quarterly results (data
   from mid-2018; results used only after their announcement date) showed the rule
   cost returns in both separate periods tested. On the live strategy it cost 5.8
   points of CAGR in 2019-2022 (trial F1). Under the X3 RED rule it cost 5.3 points
   in 2019-2022 and 3.9 points in 2023-2026 (trials V3a-V3d). It struck indebted
   companies that were turning around, which momentum already ranks correctly. The
   pass rule, declared before the tests ran, kept the check only if it added at least
   1 point in both periods. Checks 1 (pledging) and 6 (pending action) are KEPT by
   the owner's decision: they guard against rare disasters the backtest cannot see,
   pending a survivorship-free test. The check numbering is unchanged; check 2 is
   marked retired. Takes effect from the 2026-12-11 Friday; earlier verdicts stand
   as recorded.
2. RED WEEK = X3, NOT "SELL EVERYTHING". On a RED Friday nothing is sold because of
   the regime and nothing is bought. Each holding's GTT stop is RAISED to 10% below
   that Friday's close (rounded down to the tick; never lowered; a stop is not
   moved without a close for that Friday). Scan, rank and the Part C audit still
   run, so holdings ranked worse than 50 are sold Monday as usual; Part D is
   skipped. Raised stops stay after GREEN returns; each further RED Friday may raise
   them again. Evidence (README "What to do on RED", "Entry stop-loss level", stress
   battery): 2006-2019 CAGR 14.93% vs 12.46%; 2006-2026 after all tax 21.58% vs
   18.66%; robust at 8/10/12/15%; beat the old rule in 7 of 7 stress scenarios
   (doubled costs, 31.2% tax, start 2008/2010/2014/2018, Midsmall 400 only). Cost:
   worst fall -45% vs -40% (2008), and less of a V-shaped rebound (2020 +70% vs
   +91%). The technical veto was re-tested under X3 and is KEPT in full (V1, V2).
   The old rule stays selectable (config RED_ACTION = "exit_all") for rollback.
   Takes effect from the 2026-12-11 Friday.

## Amendment Log (v2.4 -> v2.5) — ordered by the owner, 7 December 2026
1. VETO CHECK 6 DEFINED (new section 2.9.6). "Pending structural corporate/regulatory
   action" was one undefined line, and two readers gave the same filings opposite
   verdicts. It now has five written strike rules (open share-changing schemes,
   control in motion, material demands, equity issuance in flight, threats to the
   listing or the accounts), a test behind them (an unfinished event that can change
   what a share is or gap the price past the stop), and a citation requirement. No
   numeric threshold elsewhere changes. Takes effect from the 2026-12-11 Friday;
   the 2026-11-27 and 2026-12-04 verdicts stand as recorded.

## Amendment Log (v2.3 -> v2.4) — corrections ordered by the owner, 15 November 2026
Twenty-one defects found by the test suite were fixed. None changes a threshold;
each makes the system do what the Rulebook already said. The ones that bear on
a trading decision:
1. DATA GAPS ARE NEVER A SIGNAL. A name whose latest price is more than 7 days older
   than the as-of date is not ranked. A holding that could not be priced, or that
   falls outside the scan's optional sector/price filter, is KEPT and marked "not
   audited" — it is no longer flagged "dropped from universe" and queued for sale.
2. THE SCAN COVERS THE TWO INDICES BY DEFAULT (it defaulted to the holdings alone,
   where no rank exit can ever fire). Index membership lists are re-fetched after
   30 days instead of being kept forever.
3. THE GATE MUST JUDGE THIS WEEK. An index source whose candles stop before the
   latest closed week is skipped (a forgotten manual file can no longer feed the
   gate), and a verdict for a different week than the cycle's is flagged.
4. THE SECTOR CAP COUNTS BY NSE INDUSTRY, not by label text, so a holding recorded
   as "Auto Components" counts against a candidate under "Automobile and Auto
   Components".
5. CHECKS THAT DID NOT RUN SAY SO. Unreachable NSE surveillance lists are reported
   as "not checked" (never "not on ASM/GSM"); an unavailable Microcap 250 list is
   reported as "cap not enforced"; a missing interest-expense figure is unverified,
   not "debt free". Interest coverage from pre-tax income adds the interest back.
6. THE RITUAL CANNOT BE STEPPED OUT OF ORDER. Advancing a step that is not the
   current one is refused, and re-advancing the journal replaces the week's row
   instead of adding a second.
7. THE BACKTEST SIZES LIKE THE LIVE PLAN. A buy that cannot be funded to 95% of its
   target is deferred, never opened as a sliver with leftover cash.

## Amendment Log (v2.2 -> v2.3) — ratified by the owner, 14 November 2026
Each of these came out of the July 2026 backtests and sweeps. They change cash handling,
the gate's index and what the research reports — never a signal threshold.
1. RED-week and idle cash is PARKED in a liquid or overnight fund, never left idle. Across
   the July runs idle RED cash cost roughly 2-4 points of CAGR a year. Parking is cash
   management only: it changes no entry, exit or regime decision.
2. The regime gate runs on NIFTY 500 (was NIFTY MIDSMALLCAP 400). Every backtest gated on
   NIFTY 500; MIDSMALLCAP 400 is only reachable as a young ETF proxy, so that gate was
   never tested over a full cycle. The stock UNIVERSE is unchanged.
3. The scoring formula is FROZEN at
   `((60% * 6M Perf) + (30% * 3M Perf) + (10% * 1M Perf)) / (3M Vol + 1M Vol)`.
   Walk-forward sweeps showed a formula chosen on 2006-2016 does not reliably win
   afterwards (on the 400+250 universe the training winner landed in the 25th percentile
   out of sample). The live ritual refuses any other formula; research may still try them.
4. Backtests report AFTER TAX (short-term 20%, long-term 12.5% above Rs 1.25 lakh a year,
   parked-cash income at 30%) and can be measured against a TOTAL-RETURN benchmark
   (NIFTY MIDSMALLCAP 400 TRI). A pre-tax result against a price index is reported as a
   stated limitation, not as the headline.
5. Gold is NOT adopted for RED weeks. It showed 23% in the backtest, but that leans on
   gold's 20-year run and adds a second bet. The parking instrument is a liquid or
   overnight fund only.
6. Promotion to broker execution is re-dated. The journal was reset on 14 November 2026,
   so the twelve shadow weeks restart with the 2026-11-13 cycle and complete on
   29 January 2027 at the earliest — one week later for every Friday missed.

NOTE: amendments 1, 2, 3 and 5 change what Rulebook v1.1 says. The Rulebook is the
governing document and lives outside this repository — mirror them there.

## Amendment Log (v2.1 -> v2.2)
1. Veto Rule 7 ("within 5% of 20-day EMA") DELETED — vetoed nearly all momentum candidates; made the 30% extension check unreachable.
2. Entry window restored: replacement loop iterates Ranks 1-15 only; unfilled slots stay in cash until next Friday.
3. Listing-age rule restored: listed < 12 months -> drop (Check 7).
4. GTT cancellation on RED: per-position at Monday exit-order placement, never bulk Friday evening (weekend-gap protection).

## System States
- HOLDINGS_LEDGER: [Ticker, Quantity, Purchase_Price, Entry_Date, Current_GTT_Stop]
- SYSTEM_REGIME: GREEN or RED
- CASH_BALANCE: investable liquid funds
- SCANNER_RANK_LIST: from Green Sigma scanner

## Phase 1: Mid-Week Passive Monitoring (Tue-Thu, 09:15-15:30)
- 1.1 Poll daily lows of holdings. If Daily_Low <= Current_GTT_Stop -> liquidation event (broker GTT fires; ledger mirrors).
- 1.2 Exit price = min(Current_GTT_Stop, day's open) — handles gap-downs.
- 1.3 Remove ticker; CASH_BALANCE += Qty x Exit_Price. INVARIANT: cash quarantined until next Friday ritual — parked in the liquid or overnight fund meanwhile, never redeployed mid-week.

## Phase 2: Friday Evening Ritual (after 18:00 IST)
- Start the ritual after 18:00 IST on Friday (owner's rule, 19 Dec 2026), when the day's closing prices are settled. The app refuses a price downloaded before 18:00 IST as the final close and blocks Step 2 until every holding and top-15 name has a final, current price, or each issue is explicitly accepted (halted stock, market holiday) and recorded in the journal.
### Part A — Regime Gate
- 2.1 Fetch weekly candles, NIFTY 500 (v2.3 — the index the backtests gated on). Another index may be run for comparison, but its decision is flagged UNTESTED and is not to be acted on.
- 2.2 Weekly Supertrend: ATR period 1, multiplier 2.5.
- 2.3 RED (close below line), v2.6 X3: regime=RED; sell nothing for the regime and buy nothing. For every holding, new GTT stop = max(current stop, Friday close x 0.90), rounded down to the tick; never lowered; not moved without that Friday's close. Advancing the gate commits the new stops to the ledger; modify each GTT Friday evening or before Monday 09:15 (never cancel). Then run Part B scan and Part C audit as usual (rank > 50 still exits Monday); skip Part D; write the journal (it records the raised stops). Rank-exit proceeds are parked (v2.3).
  (Pre-v2.6 rule, kept selectable for rollback as RED_ACTION = "exit_all": mark all holdings for Monday-open liquidation; skip scan/rank/veto; write journal; terminate; park all proceeds.)
- 2.3 GREEN (close above line): regime=GREEN; proceed to Part B.
- NOTE: RED->GREEN re-entry is implicit — Part D fills whatever slots are free on the first GREEN Friday. Under X3 the holdings were kept, so only slots freed by stops or rank exits refill; kept holdings keep their raised stops. Do not add a special case.

### Part B — Scan & Rank (GREEN only)
- 2.4 Pull constituents of both indices.
- 2.5 Drop tickers with 20-day median daily traded value < Rs 5 crore. Also do not rank a ticker whose latest price is more than 7 days old (v2.4) — it cannot be traded at that price.
- 2.6 Rank via the FROZEN scoring formula (v2.3, amendment 3) -> SCANNER_RANK_LIST. The formula is not editable in the ritual; changing it is a Rulebook amendment.

### Part C — Portfolio Audit
- 2.7 Holding rank > 50, or dropped from both indices (rank = infinity) -> flag EXIT_ORDER. A holding that could not be ranked because its price is missing or stale, or because the scan's own sector/price filter excluded it, is KEPT and reported as not audited (v2.4): a data gap is not an exit signal.

### Part D — Replacements Loop
- 2.8 Open slots = target up to 10 names (v2.8; was 8-12) minus survivors; never below 0.
- 2.9 Veto filter (eliminate-only). ITERATE RANKS 1-15 ONLY; unfilled slots stay cash (parked in the liquid or overnight fund, v2.3). Checks:
  1. ~~Promoter pledging > 20%?~~ RETIRED in v2.7: never strikes; shown as information only.
  2. ~~Interest coverage < 2 (non-financials)?~~ RETIRED in v2.6: never strikes.
  3. Price below 50-DMA?
  4. Price > 30% above 20-DMA?
  5. RSI(14) > 82?
  6. Pending structural corporate/regulatory action?
  7. Listed < 12 months?
  Any true -> drop, next rank. Missing data -> "unverified", passes with flag. Filter never ranks/picks/adds.
- 2.9.6 Check 6 defined (v2.5, 2026-12-07). The test: is there an event, announced but not finished, that can change what one share represents or gap the price beyond the 20% stop / the weekly exit? Completed events are already in the price and the trend checks handle them. Read the last 90 days of NSE/BSE announcements plus anything still open from earlier.
  - PENDING (strike) — cite the filing date and title in the Note column:
    1. Scheme of arrangement still open that changes the listed company's share capital or what a share represents: merger with a non-wholly-owned entity, demerger, share swap, capital reduction, reverse merger, delisting. A wholly-owned subsidiary merging into the parent with no shares issued is NOT pending, but only once a filing (scheme, NCLT order, board outcome) confirms it; unconfirmed counts as pending.
    2. Control in motion: open offer announced or running, change-of-control agreement, or a promoter OFS / block sale announced and not yet executed. Completed promoter selling (OFS done, minimum-public-shareholding sales, stake trims with no open offer) is NOT pending.
    3. Tax, customs or other demands only when material: total demand (tax + interest + penalty) at least 5% of market cap, the company itself states a material impact, or it stops operations (licence suspension, plant sealing, business-critical seizure). Smaller demands under appeal are NOT pending.
    4. Equity issuance in flight: rights issue before its record date, or a QIP / preferential / warrant issue approved but not allotted that is at least 10% dilution. A monitoring-agency report or Reg. 32 statement showing an actual deviation not approved by shareholders. Completed raises, nil-deviation statements and shareholder-approved changes to the use of proceeds are NOT pending.
    5. Anything else that threatens the listing or the integrity of the accounts: SEBI/exchange order against the company or its promoters (debarment, forensic audit, interim order), insolvency petition admitted, debt default or a D rating, auditor resignation citing concerns, trading suspension, USFDA warning letter or import alert at a major plant. ASM/GSM is automatic. Procedural exchange fines are NOT pending.
  - NONE — every item read and none of 1-5 applies.
  - UNCHECKED — announcements not read, or a deciding document could not be opened. Passes with a flag, as with any missing data. Never mark NONE to save time.
- 2.10 Caps: max 3 per sector (counted by NSE industry, v2.4), max 4 Microcap. Breach -> skip (within ranks 1-15). Pass -> NEW_BUY_ORDER. If the Microcap list cannot be loaded the step says the cap was not enforced.

### Part E — Finalize
- 2.11 Journal row: date, regime, holding ranks, exits, strike-outs with cited reasons, unfilled slots, stops verified (Y/N).

## Phase 3: Monday Execution (09:15-09:45) — MANUAL until promotion
- 3.0 Before the open (GREEN weeks): whatever the buys need beyond this week's exit proceeds must be back from the liquid or overnight fund and in the trading account. Redeem early enough for your fund's payout time.
- 3.1 Liquidations first: per ticker, cancel its GTT, then place sell. Never bulk-cancel. Update cash on fills.
- 3.2 Deploy cash into NEW_BUY_ORDER at ~10% weight. Grandfathered legacy positions untouched.
- 3.3 Stops: stop = fill price x 0.80; place GTT same session.
- 3.4 Clear queues; back to Phase 1.
- 3.5 Park what is not deployed, the same day, in the liquid or overnight fund: all exit proceeds on a RED week; on a GREEN week any remainder that is a slot short of the next 10% buy. Never gold, never an undersized position.

## Build Sequence
1. Phase 2 Parts A-C read-only first (fetch/compute/compare/print; no orders).
2. Run beside 2-3 manual Fridays; log divergences with root cause.
3. Add Part D plan generation; shadow per ratified ladder (12 weeks, >=10 identical plans, both fire drills, zero unexplained).
4. Broker-API execution LAST — only after promotion, which is not before 29 January 2027 (the twelfth consecutive shadow Friday counting from the 2026-11-13 cycle; each missed Friday pushes it back a week). Parameters are never tuned by the bot; parameter authority is human-only, at scheduled reviews.

Governing authority remains the one-page Rulebook v1.1 and its journal. This spec implements it; it does not amend it.
