# Strategy Feedback, Modifications, and Verification Plan

Status: planning and evaluation only. No live rule is changed by this document.

Purpose: convert the repository review into one checklist of modifications to make, evidence to
collect, and acceptance tests to run. Parameter authority remains human-only.

## Strategy freeze

- Freeze start: **19 December 2026**.
- Do not alter the following on the strength of another 2006-2026 backtest:
  - Frozen momentum formula
  - NIFTY 500 regime index
  - Weekly Supertrend (1, 2.5)
  - Top-15 buy window
  - Rank exit above 50
  - 20% entry stop
  - Up to 10 positions
  - Three names per sector
  - Four microcap positions
  - X3 RED rule
- Research may measure risk or diagnose implementation, but a candidate must not be promoted from
  the reused historical sample.
- Any future rule change needs a pre-declared forward hypothesis, acceptance rule, shadow result, and
  owner approval.

## Baseline to preserve

The honest headline used for evaluation is:

- Period: 2 February 2007 to 17 July 2026
- Universe: reconstructed point-in-time `nse_dyn`
- Prices: NSE bhavcopy, including delisted names
- Tax and trading costs: included
- X3 CAGR: approximately 20.19%
- Exit-all CAGR: approximately 18.58%
- Mid/small-cap TRI CAGR: approximately 14.18%
- Random-pick median CAGR: approximately 8.44%
- X3 worst drawdown: approximately -59.3%
- Exit-all worst drawdown: approximately -53.3%

This is a credible aggressive strategy baseline, not a guaranteed future return.

## 1. Historical sample and multiple testing

### Required action

- Mark the 2020-2026 holdout as consumed.
- Stop parameter selection on the existing 2006-2026 period.
- Preserve all 182 completed trial declarations and outcomes.
- Separate future work into:
  - **Risk/model validation:** allowed without changing the live rules.
  - **Strategy research:** requires a new forward sample.
  - **Rule promotion:** requires owner approval and shadow evidence.

### Verification

- [ ] No future trial silently removes or rewrites earlier log entries.
- [ ] Every new trial records its hypothesis and pass/fail rule before execution.
- [ ] Results identify whether the test is historical, stress-only, paper, or live forward.
- [ ] A held-out period is not reused for ranking several candidates.
- [ ] The final report shows the number of ideas tried before a candidate was selected.

## 2. X3 versus exit-all

### Required action

- Write the owner's maximum acceptable drawdown before evaluating the two rules.
- Keep X3 and exit-all as explicit side-by-side policies.
- For every future RED week, calculate and journal both counterfactual paths.
- Do not choose between them only by CAGR.

### Verification

- [ ] The owner records a numeric drawdown limit and maximum underwater duration.
- [ ] The same periods, prices, costs, taxes, and cash treatment are used for both rules.
- [ ] Each RED comparison records stops raised, exits, re-entry exposure, and resulting equity.
- [ ] The choice is re-evaluated if one rule breaches the owner's risk limit.
- [ ] A 2008-like stress case is included in the final decision.
- [ ] X3 is not described as passing its original risk test; it was retained by owner decision.

## 3. Reconstructed universe versus actual historical membership

### Required action

- Label `nse_dyn` as a **reconstructed point-in-time liquidity universe**, not a historical NSE index
  replica.
- Obtain archived constituent lists separately if available.
- Compare the reconstructed and archived universes without blending their results.

### Verification

- [ ] Every result states how membership was constructed.
- [ ] Reconstitution dates and ranking method are reproducible.
- [ ] Delisted and merged symbols remain represented while eligible.
- [ ] Symbol renames are mapped without look-ahead.
- [ ] Any comparison reports membership overlap and material price-data gaps.

## 4. Sector and industry classification

### Required action

- Build a point-in-time industry mapping.
- Keep "unknown sector" visible instead of assigning certainty.
- Define a safety rule for how the sector cap behaves when sector data is unknown.

### Verification

- [ ] Sector assignments include an effective date and source.
- [ ] Renamed or reclassified industries are handled from the correct date.
- [ ] Tests cover NSE industry aliases and manually entered ledger labels.
- [ ] Unknown-sector behavior is reported in headline and sensitivity runs.
- [ ] The app distinguishes "cap enforced" from "classification incomplete."
- [ ] H4-style sensitivity remains a required report, not hidden behind a single result.

## 5. Live and backtest data source consistency

### Required action

- Decide one authoritative source for live closing prices.
- Compare live-source prices with the NSE bhavcopy used by the research engine.
- Do not alter a Friday decision because two sources were silently mixed.

### Verification

- [ ] Every saved weekly decision identifies the price source and download timestamp.
- [ ] Live and research symbol matching is tested, including renamed symbols.
- [ ] OHLCV discrepancies have a documented tolerance.
- [ ] Discrepancies above tolerance block approval or require an explicit override.
- [ ] The backtest and live ranking are compared on the same dates and symbols.

## 6. Final Friday close

### Required action

- Add a required final-close check after the market closes.
- A price cached before the verified publishing cutoff must never be accepted as the Friday close.
- Record a bar as `final`, `provisional`, or `unknown`.

### Verification

- [ ] Test a cache written before 15:30 and read after 15:30.
- [ ] Test a cache written shortly after 15:30 but still containing an intraday value.
- [ ] Verify the chosen finalization cutoff against actual NSE bhavcopies over multiple Fridays.
- [ ] A provisional or unknown top-15 price blocks Friday advancement.
- [ ] A provisional or unknown holding blocks the affected audit decision.
- [ ] Market holidays produce `holiday/no expected session`, not a false stale-price failure.
- [ ] Manual acceptance requires a reason and is written to the journal.

## 7. Stale prices and failed refreshes

### Required action

- Return refresh status alongside every symbol's data.
- Use explicit states:
  - `fresh`
  - `provisional`
  - `stale`
  - `download_failed`
  - `missing`
- Do not silently substitute stale cache data after a failed download.

### Verification

- [ ] A failed refresh with a one-day-old cache is marked `download_failed` or stale, not clean.
- [ ] A price older than seven calendar days is not ranked.
- [ ] The UI shows which names and dates failed.
- [ ] Holdings without data are kept but reported as not audited, not sold as dropped.
- [ ] A top-15 candidate with failed or stale data cannot become a buy.
- [ ] Retry behavior is tested after a temporary provider outage.

## 8. Same symbol as SELL and BUY

### Required action

- Exclude all ledger symbols from new-buy consideration until a filled sale is confirmed and the
  ledger is updated.
- Add a final Monday-plan invariant: no symbol may appear in both SELL and BUY.

### Verification

- [ ] Test an ACTIVE holding.
- [ ] Test a PENDING_EXIT holding.
- [ ] Test a holding whose sale was rejected or not recorded.
- [ ] Test a GREEN re-run after a RED result.
- [ ] The plan fails visibly on conflict rather than presenting contradictory instructions.
- [ ] Existing PENDING_EXIT state is reconciled before the next Friday.

## 9. Delisting, suspension, merger, and untradeable holdings

### Required action

- Preserve the H2 last-close and H3 zero-value cases.
- Add documented stress cases for 25% loss, 50% loss, zero value, and temporary no-liquidity
  periods.
- Define a live procedure for a suspended or no-bid stock.

### Verification

- [ ] Each delisting case has the same universe and other assumptions.
- [ ] Mergers and symbol changes are distinguished from true insolvency or delisting.
- [ ] Capital locked in an untradeable position is excluded from available buy cash.
- [ ] Position valuation reports "unknown/untradeable," not an invented executable price.
- [ ] Drawdown and CAGR sensitivity are reported for every loss assumption.

## 10. Execution assumptions

### Required action

- Record planned and actual Monday execution separately.
- Model order rejection, partial fill, opening gap, and additional slippage.
- Apply safety blocks when an exit has not filled before a replacement buy.

### Verification

- [ ] Planned quantity is compared with actual broker quantity.
- [ ] Planned price is compared with actual fill and charges.
- [ ] Buys are blocked when required exit proceeds have not settled.
- [ ] Partial exits cannot create over-allocation.
- [ ] Stop fills use the documented conservative rule.
- [ ] Actual execution differences are classified separately from strategy performance.

## 11. Stop-loss fill quality

### Required action

- Preserve `min(stop, day's open)` as the backtest assumption.
- Add stress at open, gap low, and adverse additional slippage.
- Record real GTT executions from shadow/live trading.

### Verification

- [ ] Stop tests cover normal execution, gap-down execution, and halt/no-print cases.
- [ ] A stop can only be raised, never lowered, except through a documented new position.
- [ ] RED stop raises include Friday date, old stop, new stop, and broker update status.
- [ ] Broker-confirmed fill is compared with the simulated fill.
- [ ] A missing stop confirmation is reported as an execution risk.

## 12. Corporate and regulatory actions

### Required action

- Store event name, announcement timestamp, source, company, event type, completion status, and
  effective/ex-date.
- Use only events visible before the relevant Friday.
- Require a citation for every strike.

### Verification

- [ ] Backtest events cannot use information announced after the decision date.
- [ ] Schemes, rights issues, demands, control changes, SEBI actions, and suspension actions follow
  the written rules.
- [ ] ASM/GSM outage is shown as unchecked, never as clear.
- [ ] Completed events stop being marked pending.
- [ ] A "none pending" manual assessment records that the announcements were actually reviewed.
- [ ] Each strike can be reconstructed from source evidence.

## 13. Technical veto stability

### Required action

- Freeze the complete technical veto.
- Record its forward effects by check:
  - 50-DMA
  - 30% extension
  - RSI above 82
- Track both saved losses and missed gains.

### Verification

- [ ] Full veto, 50-DMA-only, and veto-off are not mixed in the live path.
- [ ] Every struck buy records which check fired.
- [ ] Shadow review records how struck candidates performed over 4, 13, and 26 weeks.
- [ ] No change is made from historical-period disagreement alone.

## 14. Tax modelling

### Required action

- Keep current-tax assumptions as the baseline.
- Add stress at the owner's realistic tax treatment.
- Track purchase lots separately where top-ups or partial sales are eventually supported.

### Verification

- [ ] STCG, LTCG, exemption, losses, parking income, cess, and surcharge treatment are explicit.
- [ ] Each result states whether exit tax was applied to open positions.
- [ ] Benchmark and strategy use equivalent tax treatment.
- [ ] Tax-lot tests cover buys, partial sells, average-ups, and carried losses.
- [ ] A harsher-tax sensitivity is reported beside the baseline.

## 15. Cash parking and transfer friction

### Required action

- Record actual parking-fund and broker cash-transfer timing.
- Include liquidity in transit in the available-cash calculation.
- Stress delayed redemption and delayed settlement.

### Verification

- [ ] Monday plan distinguishes cash owned from cash available to trade.
- [ ] Redemption timing is recorded before scheduled buys.
- [ ] Cash in transit is not counted as deployable cash.
- [ ] Parking yield uses a realistic source and is not an unjustified constant.
- [ ] RED-week cash and GREEN-week unused cash are traced through settlement.

## 16. Live proof

### Required action

- Continue weekly shadow execution until at least 12 consecutive valid weeks are complete.
- Require at least one observed RED period before scaling.
- Record data, decision, and execution problems separately.

### Verification

- [ ] Week contains the rule version used.
- [ ] Data source, freshness, regime, rankings, exits, buys, and skips are reproducible.
- [ ] At least 10 shadow plans match the manual calculation or every divergence is explained.
- [ ] One RED spell and one stop event are covered.
- [ ] No unexplained deviation remains at promotion.
- [ ] Capital is not increased before these gates pass.

## 17. Capacity and market impact

### Required action

- Re-run at realistic capital tiers and use NSE traded-value data.
- Cap participation at tested fractions such as 1%, 2.5%, and 5% of daily traded value.
- Report the largest deployable capital before material degradation.

### Verification

- [ ] Test at Rs 10 lakh, Rs 50 lakh, Rs 1 crore, and Rs 5 crore.
- [ ] Also test the growing SIP path rather than only a constant starting amount.
- [ ] Each buy is compared with Monday volume and opening traded value.
- [ ] Partial-fills and skipped entries remain in the simulation results.
- [ ] Capacity changes report CAGR, drawdown, unfilled orders, and slippage.
- [ ] A hard maximum strategy AUM is written into the operating policy.
- [ ] Late SIP ending capital is not quoted as executable until this passes.

## 18. Live versus research controls

### Required action

- Restrict the live ritual to the ratified index, filter, formula, and RED rule.
- Put alternatives behind a separate research mode that cannot mutate the live ledger.

### Verification

- [ ] Live API requests reject an unratified formula.
- [ ] Live UI cannot advance with an unratified index or filter.
- [ ] A research selection is labelled unratified and cannot create live Monday orders.
- [ ] Backtest state cannot write to the live ledger or journal.

## 19. Reopening and ledger reconciliation

### Required action

- Store committed ledger changes as traceable, reversible events.
- Require reconciliation whenever a committed step is reopened.
- Separate "preview", "committed", "broker-executed", and "reconciled" state.

### Verification

- [ ] Reopening RED after stops were raised shows the original and proposed state.
- [ ] Reopening an exit does not silently leave PENDING_EXIT in the ledger.
- [ ] A broker-executed action cannot be rolled back in software.
- [ ] Corrections require a reason and audit record.
- [ ] Deleting a cycle cannot delete evidence of an executed trade.

## 20. Privacy and backup

### Required action

- Keep the GitHub repository private.
- Move the authoritative live ledger and journal outside the Git-tracked source tree if wider sharing
  or automation is planned.
- Keep encrypted backups off the current computer.

### Verification

- [ ] The repository visibility is checked and recorded.
- [ ] No secrets, broker credentials, or access tokens exist in Git.
- [ ] Live positions and quantities are absent from public or anonymized distributions.
- [ ] Backup restoration has been tested.
- [ ] Copying or cloning the project does not accidentally copy the live financial state.

## Final acceptance gates

The strategy can be treated as operationally ready only when all gates below are met:

1. Strategy rules have remained frozen through the forward period.
2. Live and research data reconcile at the required tolerance.
3. Final-close and failed-refresh checks block unsafe plans.
4. No plan contains a same-symbol SELL and BUY conflict.
5. X3 versus exit-all has been decided against the owner's drawdown limit.
6. Capacity is proven at the intended capital.
7. At least 12 consecutive valid shadow weeks are complete.
8. At least one RED spell and one real stop event are covered.
9. Actual fills, slippage, and cash timing are reconciled.
10. No unexplained live deviation remains.
11. Real state is backed up and protected.

## Is 20% CAGR a good strategy?

**Yes, if the 20% is sustained after tax, costs, realistic slippage, capacity constraints, and full
drawdown risk, it is a very good aggressive equity strategy.**

Its edge is meaningful because the honest baseline:

- beats the approximate 14% benchmark by around six percentage points annually;
- greatly exceeds the random-selection baseline;
- retains its ranking across several start dates;
- holds after the research corrections used for tax and trading costs.

It is not automatically a suitable or dependable strategy because:

- a -53% to -59% drawdown is severe;
- recovery may take several years;
- X3 failed one of its original risk limits;
- live execution has limited evidence;
- realistic capacity is still unknown;
- the 2020-2026 historical sample is consumed.

Therefore the correct conclusion is:

> A verified 20% CAGR would be excellent for an aggressive small/microcap strategy, but only if the
> investor accepts a realistic 50-60% drawdown and the forward evidence confirms that the return
> survives live prices, execution, capacity, and taxes. Until then, 20% is a research estimate, not a
> promised portfolio outcome.
