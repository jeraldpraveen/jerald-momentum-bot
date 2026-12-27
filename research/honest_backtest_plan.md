# Honest (survivorship-free) backtest — declared plan

Declared 10 Dec 2026, about 23:55 IST. Written before any trial on the NSE bhavcopy data was run.
Trials: `research/trials_honest.json`. Results are appended to `research/trial_log.jsonl`.

## Data
- NSE daily bhavcopies, Jan 2006 to Dec 2026, series EQ/BE/BZ. Built by `research/build_nse_universe.py`.
- **Prices:** split and bonus adjusted. Ratios come from NSE corporate-action records, and each ratio is
  confirmed by the price gap on its ex-date. Dividends are not adjusted (price return only), which
  is slightly conservative compared with yfinance.
- **Universe (`nse_dyn`):** reconstituted every March and September. Stocks are ranked by
  6-month median daily traded value, and ranks 101–750 are in. Ranks 501–750 form the microcap sleeve.
  Stocks that were later delisted stay in for the periods they qualified.
- **Window:** 2007-02-02 to 2026-07-17. It starts a year after the data begins, because the score
  needs 252 sessions.

## Runs (each with X3 and the old exit-all rule)
| id | what | purpose |
|---|---|---|
| H0 | yfinance, today's fixed universe | reference, the same setup as earlier research |
| H1 | NSE prices, today's fixed universe | effect of the data source alone |
| H2 | NSE prices, point-in-time universe, delisted holdings exit at last close | **headline** |
| H3 | H2, but a delisted holding is worth zero | worst case |
| H4 | H2, but stocks with no known sector share one sector bucket | sector-cap sensitivity |
| RND 1–5 | H2 X3 with random picks | no-skill baseline |
| P2-45 / P2-90 | H2 X3 + structured pending-action veto | check 6 test |

Survivorship effect = H1 minus H2.

## Pass rules (fixed now)
- **A. X3 still beats exit-all.**
  - On H2, X3's after-tax CAGR must be at least exit-all's.
  - X3's max drawdown must be no more than 5 points worse.
  - The same must hold on H3 and H4.
  - If A fails, X3 is flagged for the owner's review. No live change is made without the owner.
- **B. The strategy has an edge on honest data.**
  - H2-X3 CAGR must beat the Midsmallcap 400 TRI over the same window.
  - It must also beat the median of the five random-pick runs.
  - If B fails, that is reported plainly.
- **P2 (pending-action check).** The live check stays unless the data shows it clearly hurts.
  - "Clearly hurts" means CAGR at least 1.0 point lower than H2-X3, no drawdown improvement, and at
    least 20 struck buys.
  - Fewer than 20 strikes means the result is inconclusive and the check stays.
  - Known bias: NSE's list has no announcement dates, so "pending" means an ex-date within the next
    45 (or 90) days. This assumes an event is known earlier than it may have been, which favours
    the veto.
- **No tuning.** No parameter is tuned on these results. Any follow-up idea becomes a new
  declared trial.

## Results (run 11 Dec 2026, 03:45–04:30 IST; details in README "Honest backtest")
- **A: FAILED.**
  - H2: X3 20.19% vs 18.58% CAGR, but max drawdown −59.28% vs −53.31% (5.97 points deeper, limit 5).
  - H3: the same drawdown gap.
  - H4: X3 20.81% vs 21.50% CAGR.
  - X3 is flagged for the owner's review. No live change has been made.
- **B: PASSED.** H2-X3 20.19% vs TRI 14.18% and a random-picks median of 8.44% (range 5.12–9.95%).
- **P2: check kept.**
  - 45-day window: 13 strikes, inconclusive.
  - 90-day window: 29 strikes, +0.04 points CAGR, same drawdown, no harm.
- **Survivorship effect (H1 − H2):** X3 −2.04 points, exit-all −2.54 points.
- **Known gap in H1:** 3 of today's 651 names are absent from the NSE store under their current symbols (HEG was renamed HEGAM; ICICIPRULI; MAHSCOOTER).

## P1 — pledging check (declared 11 Dec 2026, ~10:00 IST, before any pledge data was parsed)
- **Data:** NSE shareholding-pattern XBRL, only for the filing in force in each week a stock reached
  the buy shortlist in the honest H2-X3 run (1,323 files). Collection: `research/build_pledge_items.py`
  and the step E collector.
- **Point in time:** a filing counts only from its NSE broadcast time, strictly before the Friday.
  Weeks with no XBRL (before March 2018) are unknown, and unknown passes, as in the live rule.
- **Measure:** promoter shares pledged or encumbered as a percentage of promoter holding. This is the
  live rule's "promoter pledging". Sensitivity: the same shares as a percentage of total shares.
- **Runs:** H2 settings with X3, from 2018-07-06 to 2026-07-17, with and without the pledge veto
  (strike above 20%). Sensitivity runs: thresholds 10% and 50%, and the total-shares basis at 20%.
- **Pass rule (same asymmetry as P2):** the live check stays unless the data shows it clearly hurts.
  - "Clearly hurts" means CAGR at least 1.0 point lower than without the veto, no drawdown
    improvement, and at least 20 struck buys.
  - Fewer than 20 strikes means the result is inconclusive and the check stays.
- **Descriptive only (no decision rides on it):** the 13-week forward return of struck names
  compared with shortlisted names that were not struck.
- **No tuning:** no threshold is chosen from these results.

### P1 results (run 11 Dec 2026, 21:15 IST)
Data: 1,323 XBRL filings requested, 1,317 on NSE, **all 1,317 parsed** (348 zero by the "no pledge"
flag, 0 unknown, 0 impossible values), 560 symbols, `shareholding/pledges.csv`. Only 51–54 of about
3,900 weekly checks per run found no filing in force (unknown passes).

| Run | Veto | CAGR | Max DD | Sharpe | Trades | Checks struck / known / unknown |
|---|---|--:|--:|--:|--:|---|
| PLG-BASE | none | **27.68%** | **−22.14%** | 1.216 | 249 | – |
| PLG-20 (declared) | promoter > 20% | 22.31% | −30.23% | 1.050 | 258 | 596 / 3,934 / 52 |
| PLG-10 | promoter > 10% | 21.61% | −24.14% | 1.011 | 265 | 797 / 3,960 / 54 |
| PLG-50 | promoter > 50% | 28.61% | −24.97% | 1.255 | 248 | 228 / 3,881 / 52 |
| PLG-20T | total > 20% | 27.35% | −26.78% | 1.206 | 249 | 300 / 3,897 / 51 |

**Verdict under the declared rule: the 20% pledge veto CLEARLY HURTS.** CAGR −5.37 points (limit
1.0), drawdown 8.1 points *worse* (no improvement), 72 distinct shortlisted names above 20% (≥ 20).
The pre-declared consequence is that the live check does not stay. It is flagged for the owner's
decision; the live rule is unchanged until then. Sensitivities agree or are neutral: 10% hurts more,
50% and the total-shares basis are within noise and still worsen drawdown. No threshold is chosen
from these results.

**Descriptive (no decision rides on it).** 13-week forward return of every shortlisted symbol-week,
2018-07 to 2026-07 (3,937 symbol-weeks; 58 unknown):

| Promoter pledge | Symbol-weeks | Names | Mean 13w | Median 13w | Up |
|---|--:|--:|--:|--:|--:|
| 0% | 2,947 | 450 | 5.4% | 0.7% | 51.7% |
| 0–10% | 368 | 61 | 10.7% | 8.1% | 63.0% |
| 10–20% | 143 | 27 | 9.6% | 5.9% | 64.3% |
| 20–50% | 243 | 45 | 22.6% | 10.0% | 60.9% |
| > 50% | 178 | 35 | 6.5% | 4.0% | 56.2% |

Names the 20% veto would strike out-returned the kept names in 8 of 9 calendar years (2018 was the
exception: −6.3% against −1.7%). Tail: the share of symbol-weeks followed by a fall of more than 40%
within 26 weeks was 6.4% for pledge > 20% against 7.9% for the rest.

**Limits.** XBRL starts in 2018, so the test cannot see 2008 or earlier, the era of the worst
pledge-driven collapses; 2018–2026 includes a strong rally in heavily pledged small caps. One
8-year window, about 250 trades: path effects are large (the 50% veto *raised* CAGR while the 20%
veto cut it by 5 points). The live check applies to ranks 1–15; the backtest strikes any survivor,
which only matters if a struck name would never have been bought.

## C1 — idle cash in a home-loan overdraft (declared 11 Dec 2026, before running)
- **Question:** what changes if idle cash (RED weeks and unfilled slots) sits in the owner's SBI
  home-loan overdraft instead of a liquid fund?
- **Owner's figures:** outstanding about Rs 1.1 Cr, 8% floating, old tax regime, interest about
  Rs 8.76 L a year. Section 24(b) caps the deduction at Rs 2 L, so parking up to
  (8.76 L − 2 L) / 8% = **Rs 84.5 L** keeps the full deduction, and the saving is 8% tax-free.
  Between Rs 84.5 L and Rs 1.1 Cr the deduction is lost at the backtest's 30% slab: 8% × 0.7 =
  5.6% tax-free. Above Rs 1.1 Cr: the liquid fund, 6.5% taxed (current default).
- **Runs** (H2 settings, 2007-02-02 to 2026-07-17, engine knob `cash_tiers`), each for X3 and exit-all:
  - CASH-FREE: 8% tax-free on all idle cash (upper bound);
  - CASH-REAL: the three tiers above, in today's rupees.
- **Baseline:** HON-H2-X3 / HON-H2-EX (6.5% taxed).
- **Reported, no pass rule** (this is a funding choice, not a strategy rule): CAGR, worst fall,
  money gained, and whether the X3-against-exit-all comparison changes under pass rule A's terms.
- **Not modelled:** the loan balance shrinking with repayment, rate changes over time (8% flat),
  the backtest's capital (Rs 10 L at the start) differing from the live account's.

## T1 — technical veto and the "plain" strategy on the honest universe (declared 13 Dec 2026, before running)
- **Why:** the technical veto was last tested (V1/V2, 9 Dec) on the survivorship-biased universe.
  The owner also asked for the plain strategy's return: X3, no technical veto, no fundamental veto,
  every empty slot filled from ranks 1–15 in rank order.
- **Settings:** H2 (nse_dyn, NSE prices, delisted at last close, X3 tighten 10%),
  2007-02-02 to 2026-07-17, after tax. Baseline HON-H2-X3 (20.19%, −59.28%). The fundamental
  veto is not simulated in any run (pledging/pending-action knobs off), so "no fundamental veto"
  is already the baseline's state.
- **Runs:** TV-OFF (technical veto off), TV-50 (only the 50-DMA strike, as V2), PLAIN (veto off
  and the sector/microcap caps off: MAX_PER_SECTOR = MAX_MICROCAP = 99).
- **Pass rule for removing the technical veto (same as V1/V2):** veto-off must be at least 1.0 point
  CAGR better in BOTH 2007–2019 and 2020–2026-07 (from year-end equity) with no deeper full-period
  worst fall; otherwise the veto stays. TV-50 is judged the same way against the full veto.
- **PLAIN:** descriptive only; no live change rides on it.

### T1 results (run 13 Dec 2026)
| Run | CAGR | 2007–2019 | 2020–2026-07 | Worst fall | Sharpe | Rs 10 L → |
|---|--:|--:|--:|--:|--:|--:|
| HON-H2-X3 (full veto + caps, baseline) | 20.19% | 12.83% | 36.42% | −59.28% | 0.906 | Rs 3.62 Cr |
| T1-TV-OFF (no technical veto) | 21.25% | 15.69% | 33.29% | −57.00% | 0.956 | Rs 4.30 Cr |
| T1-TV-50 (50-DMA strike only) | 21.42% | 15.82% | 33.52% | −57.79% | 0.954 | Rs 4.42 Cr |
| T1-PLAIN (no veto, no caps) | 21.65% | 15.89% | 34.13% | −55.98% | 0.971 | Rs 4.59 Cr |

**Verdict under the declared rule: the technical veto STAYS.** Veto-off was +2.86 points better in
2007–2019 but −3.13 points worse in 2020–2026; the rule needs at least +1 in both. TV-50 the same
(+2.99 / −2.90). The split is a sign that the veto's effect is period noise, not a stable edge in
either direction: over the whole period, no-veto was +1.06 points with a 2.3-point shallower fall.
On the biased universe (V1) the veto had looked helpful in 2006–2019; on the honest universe that
period reverses.

**PLAIN (descriptive):** 21.65% after tax, worst fall −56.0%, against the full system's 20.19% and
−59.3%. Removing the caps on top of the veto added a further +0.4 points, within noise.

## R1 — Rebound mode (declared 13 Dec 2026, before any run)
- **Origin, stated plainly:** the idea came from looking at the T1 year-by-year table (the plain
  strategy won big in 2009 and 2020), so the test is run on the same data the idea came from.
  A pass is therefore WEAK evidence, not proof; a fail ends the idea.
- **Rule (fixed now, not tuned afterwards):** when the regime turns GREEN after a RED spell in which
  the midsmall400 TRI closed at least **30%** below its 52-week high on some RED Friday
  (point-in-time), the technical veto is switched **off for 26 Fridays** counted from that first
  GREEN week, then back on. Everything else as HON-H2-X3 (X3, caps, honest universe, after tax).
- **Pass rule:** at least 1.0 point CAGR better than HON-H2-X3 in BOTH 2007–2019 and 2020–2026-07
  (from year-end equity), with no deeper full-period worst fall. No other fall_pct / weeks values
  will be tried if it fails.

### R1 results (run 14 Dec 2026)
| Run | CAGR | 2007–2019 | 2020–2026-07 | Worst fall | Sharpe | Rs 10 L → |
|---|--:|--:|--:|--:|--:|--:|
| HON-H2-X3 (baseline) | 20.19% | 12.82% | 36.42% | −59.28% | 0.906 | Rs 3.62 Cr |
| R1-REBOUND-X3 | 20.33% | 13.81% | 34.56% | −58.68% | 0.912 | Rs 3.71 Cr |

Triggers (veto off 26 weeks each, 104 weeks in all): 2008-05-02 (spell fall −43%, a false dawn
inside the bear market), 2008-12-19 (−71%), 2012-01-27 (−33%), 2020-05-01 (−37%).
Trigger years vs baseline: 2009 +47.5% vs +35.8%; 2012 +19.7% vs +16.5%; 2020 +102.4% vs +99.1%;
but 2021 +36.1% vs +43.1% (names bought veto-free in 2020 crowded out later buys).

**Verdict: FAIL — rebound mode is dropped.** +0.99 points in 2007–2019 (just under the +1 bar) and
−1.86 points in 2020–2026. Per the declaration, no other fall_pct / weeks values will be tried.
It captured part of 2009 but not most of the plain strategy's edge, which came from 2017 and
2020's full year as much as from post-crash rebounds.

## L1 — Large-cap universe, same rules (declared 14 Dec 2026, before building or running)
- **Question:** what do the unchanged X3 rules give on large caps, and are its good/bad years
  different from the small-cap system's? Descriptive only — no live change rides on it.
- **Universes**, built from the same NSE bhavcopy data with the same method as nse_dyn (point-in-time,
  6-month median traded value, Mar/Sep reconstitution, delisted names kept), only the rank band changes:
  `nse_dyn_lc100` = ranks 1–100, `nse_dyn_lc200` = ranks 1–200. No microcap sleeve. Most large caps
  have no known sector in our files, so the 3-per-sector cap rarely binds (same limitation as nse_dyn).
- **Runs:** L1-LC100-X3, L1-LC200-X3: everything as HON-H2-X3 (X3, technical veto, caps, rank exit
  > 50, top-15 shortlist, after tax, 2007-02-02 to 2026-07-17). Rank exit > 50 is half the LC100
  universe — kept unchanged on purpose ("same rules").
- **Expectation written before running:** clearly below 20% CAGR, with a shallower worst fall.
- **Step 2 (a switching rule) only if** the large-cap run's yearly returns differ materially from
  the small-cap system's, AND it is declared afresh before any run. No switching rule will be
  shaped by reading these yearly results.

### L1 results (run 14 Dec 2026)
| Run | CAGR | 2007–2019 | 2020–2026-07 | Worst fall | Sharpe | Rs 10 L → | Yearly corr. with HON-H2-X3 |
|---|--:|--:|--:|--:|--:|--:|--:|
| HON-H2-X3 (small/mid/micro, ranks 101–750) | 20.19% | 12.82% | 36.42% | −59.28% | 0.906 | Rs 3.62 Cr | — |
| L1-LC100-X3 (ranks 1–100) | 7.37% | 5.26% | 11.73% | −37.25% | 0.478 | Rs 40 L | 0.70 |
| L1-LC200-X3 (ranks 1–200) | 13.72% | 7.79% | 26.56% | −51.01% | 0.726 | Rs 1.23 Cr | 0.93 |

Expectation (lower CAGR, shallower fall) confirmed. The rules have little edge on large caps:
LC100 is below the small/mid TRI (14.2%) and likely below a plain large-cap index fund. LC100 beat
the small-cap system by 5+ points only in 2008, 2009, 2015 and 2018 — 4 of 20 years, and it still
lost 32% in 2008. LC200 moves with the small-cap system (corr. 0.93), so switching to it gains nothing.
**Verdict: no step 2.** A switching rule would have to pick those 4 years in advance; any rule
designed now would be fitted to them. Universe switching is dropped.

## N1 — Number of holdings (declared 18 Dec 2026, before running)
- **Question:** does holding about 8, 12 or 15 names beat the current ~10 (10% each)?
- **Runs:** as HON-H2-X3, only position_weight_pct changes: N1-8 = 12.5%, N1-12 = 8.33%,
  N1-15 = 6.67%. Caps unchanged (max 3 per sector, max 4 microcaps), shortlist ranks 1–15.
- **Pass rule for changing the live size:** at least +1.0 point CAGR over HON-H2-X3 in BOTH
  2007–2019 and 2020–2026-07, with no deeper worst fall. Otherwise ~10 names at 10% stays.

### N1 results (run 18 Dec 2026)
| Run | CAGR | 2007–2019 | 2020–2026-07 | Worst fall | Sharpe | Rs 10 L → |
|---|--:|--:|--:|--:|--:|--:|
| N1-8 (12.5% each) | 18.87% | 10.32% | 37.96% | −56.76% | 0.855 | Rs 2.92 Cr |
| HON-H2-X3 (~10, 10% each) | 20.19% | 12.82% | 36.42% | −59.28% | 0.906 | Rs 3.62 Cr |
| N1-12 (8.33% each) | 17.87% | 11.42% | 31.94% | −58.95% | 0.851 | Rs 2.48 Cr |
| N1-15 (6.67% each) | 16.22% | 9.88% | 30.01% | −53.72% | 0.844 | Rs 1.88 Cr |

**Verdict: no size passes; ~10 names at 10% stays.** 8 names: −2.50 / +1.54. 12: −1.40 / −4.48.
15: −2.94 / −6.41. More names dilutes into weaker ranks and loses return; 15 names cuts the worst
fall by about 5.6 points but costs about 4 points a year. The 10-name result being the best of four
is partly luck (2007 alone: 78.6% vs 43–62%), so read it as "10 is fine", not "10 is optimal".

**N1 flaw found 18 Dec 2026 (before N2):** N1 ran with TARGET_PORTFOLIO_MAX = 12, so N1-15
could never hold more than 12 names: it was "12 names at 6.67%, ~20% idle cash", not 15 names.
N1-8, N1-10 (baseline) and N1-12 were not affected. N1-15's figure is void; N2 replaces it.

## N2 — Number of holdings, start-date robustness (declared 18 Dec 2026, before running)
- **Sizes:** 6, 8, 10, 12, 15 names. Each: position_weight_pct = 100/N and the slot cap
  TARGET_PORTFOLIO_MAX = N (config_overrides), so every size can actually be filled.
  Shortlist ranks 1–15, caps (3/sector, 4 microcaps), X3, honest universe, after tax, as HON-H2-X3.
- **Start sets (end 2026-07-17 for all):** S1 2007-02-02, S2 2007-02-09, S3 2007-02-16,
  S4 2007-02-23, S5 2008-01-04 (removes the 2007 first-year effect). 25 runs.
- **Rule for the best size, fixed now:** the size with the highest CAGR averaged over the 5 start
  sets is the data's best. The live target (10) changes to another size only if that size beats
  10 by at least +1.0 point CAGR on average across the 5 sets, beats 10 in at least 4 of the 5
  sets, beats it on average in both 2007–2019 and 2020–2026-07 (S1–S4; S5 counts from 2008),
  and its average worst fall is not deeper than 10's. Otherwise "up to 10" stays.
- **15 vs 10:** "15 is worse" is confirmed if 15 loses to 10 in at least 4 of the 5 sets.

### N2 results (18 Dec 2026, 25/25 runs, X3, after tax, end 2026-07-17)

| Size | S1 | S2 | S3 | S4 | S5 (2008) | Mean | 2007–19 | 2020–26 | Mean worst fall | Beat 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| 6  | 18.55 | 18.79 | 18.55 | 19.34 | 17.74 | 18.59 | 12.49 | 31.60 | −58.94 | 0/5 |
| 8  | 18.87 | 19.00 | 18.89 | 20.11 | 19.31 | 19.24 | 10.71 | 37.95 | −56.07 | 1/5 |
| 10 | 20.19 | 19.74 | 19.74 | 20.46 | 18.29 | 19.68 | 12.37 | 35.50 | −58.00 | — |
| 12 | 17.87 | 17.78 | 17.79 | 18.58 | 16.66 | 17.74 | 11.12 | 31.93 | −57.72 | 0/5 |
| 15 | 16.43 | 16.40 | 16.62 | 17.49 | 16.08 | 16.60 |  9.12 | 32.81 | −54.84 | 0/5 |

(Subperiod figures are annualised averages over the 5 sets; 2007–19 runs to end-2019, 2020–26 from end-2019 to 2026-07-17.)

**Verdict under the declared rule:** 10 has the highest mean CAGR. No size beats 10 by +1.0 point
on average, so "up to 10" stays. 15 lost to 10 in 5 of 5 sets → "15 is worse" confirmed; 12 also
lost 5/5. Caveat: 8 is close (−0.45 points on average, a 2-point shallower average worst fall, and it
beat 10 in the 2008 start). Read 8–10 as a near-tie with 10 slightly ahead, and 12+ as clearly worse.

**N2 follow-up: 8 vs 10, leaving out 2007 (computed 18 Dec 2026, after the verdict; not part of the declared rule).**
10's whole-period lead over 8 comes from the 2007 part-year (S1: 10 made 78.6%, 8 made 43.4%; average gap
−35.6 points over S1–S4). CAGR from end-2007 to 2026-07-17:

| Start | 8 names | 10 names |
|---|---|---|
| S1 2007-02-02 | 17.65 | 17.62 |
| S2 2007-02-09 | 17.84 | 17.29 |
| S3 2007-02-16 | 17.86 | 17.29 |
| S4 2007-02-23 | 18.34 | 17.28 |
| S5 2008-01-04 (full run) | 19.31 | 18.29 |

Year by year (2008–2026), 8 was ahead in all 5 sets in 2008, 2011, 2016, 2018, 2020, 2021, 2025, 2026, and 10 was ahead in all 5 sets in
2009, 2010, 2012, 2013, 2019, 2022, 2023. Neither size is consistently ahead. Conclusion: 8 and 10 are a tie; 10 stays live
because it passed the declared rule (8 did not beat 10 by +1.0 point), not because the data shows it is better. 12 and
15 remain clearly worse.

## SIP1 — Monthly contributions: what to do with new money (declared 18 Dec 2026, before running)

- **Setup:** honest universe (nse_dyn, NSE prices, delist 10d), X3, 10 names at 10%, cap 10, after tax,
  costs + slippage as baseline. Start with Rs 1,00,000; add Rs 1,00,000 on the first Friday of every
  month. End 2026-07-17. Starts S1–S5 as N2. Ids `SIP-{A..D}-{S1..S5}`.
- **Methods** (new buys always come first; top-ups run in the first GREEN week on/after a deposit):
  - **A** none — as the live system: new money waits; each new buy is 10% of total equity.
  - **B** below — top up every holding worth < 90% of target (10% of equity) back to target.
  - **C** ranked — as B, only holdings ranked 1–15 that week (the same window a new buy needs).
  - **D** reset — as B, and trim holdings worth > 111% of target back to target (taxed).
  - A topped-up stop = max(old stop, new average cost × 0.8): a stop is never lowered.
- **Measures:** XIRR after exit tax (primary), final corpus, time-weighted CAGR (unit NAV) for
  2007–19 and 2020–26, NAV worst fall, average idle cash, top-up/trim counts; SIP into
  MidSmall400 TRI on the same dates (after its exit tax) for reference.
- **Rule:** a method replaces A only if its mean XIRR after exit tax beats A's by >= +1.0 point,
  it beats A in >= 4 of 5 start sets, its mean NAV CAGR beats A's in both 2007–19 and 2020–26,
  and its mean NAV worst fall is not deeper than A's. Otherwise A (no averaging) stays.
- **Known limits:** a top-up merges into the holding, so its tax holding period counts from the
  first buy (can understate tax where a top-up is sold within a year of being bought but over a
  year after the first buy); integer shares at small sizes (Rs 10k positions early on).

### SIP1 results (19 Dec 2026, 20/20 runs; Rs 1L start + Rs 1L/month, invested Rs 2.32 Cr, end 2026-07-17)

| Method | XIRR after exit tax (S1..S5) | Mean | Final after exit tax | NAV CAGR | 2007–19 | 2020–26 | NAV worst fall | Rupee worst fall | Top-ups / trims | Beat A |
|---|---|---|---|---|---|---|---|---|---|---|
| A none   | 23.13 23.13 23.13 23.14 23.70 | 23.25 | 31.93 Cr | 19.49 | 11.81 | 36.17 | −55.87 | −29.52 | 0 / 0     | — |
| B below  | 23.11 23.11 23.12 23.13 23.85 | 23.26 | 31.98 Cr | 19.81 | 12.22 | 36.26 | −56.04 | −29.68 | 96 / 0    | 1/5 |
| C ranked | 23.19 23.19 23.19 23.20 23.71 | 23.30 | 32.14 Cr | 19.72 | 12.00 | 36.45 | −56.57 | −30.32 | 54 / 0    | 5/5 |
| D reset  | 22.57 22.57 22.57 22.58 23.36 | 22.73 | 29.99 Cr | 19.12 | 11.72 | 35.13 | −54.69 | −26.96 | 127 / 186 | 0/5 |

Same SIP into MidSmall400 TRI, after its exit tax: XIRR 15.89%. Average idle cash ~39% in every method
(same as the lump-sum baseline: ~5% in GREEN weeks, ~83% in RED weeks).

**Verdict under the declared rule: A (no averaging) stays.** B: +0.01, 1/5 → fail. C: +0.05 (rule needs
+1.0) and a deeper worst fall → fail, despite 5/5. D: −0.52, 0/5 → fail (trims cost short-term tax and cut winners).

**Caveats found after running:** (1) S1–S4 are near-duplicates for a SIP — the Rs 1L start is tiny next to
Rs 2.3 Cr of identical monthly deposits from Mar 2007 — so the test has ~2 independent starts (2007, 2008), not 5.
(2) Capacity is not modelled: by the late years positions are ~Rs 3 Cr each in small/micro caps, filled at
Monday open with fixed slippage — the late-year rupee figures are overstated until a volume-capped test is run.
Both caveats apply to all four methods alike, so the A-vs-B/C/D comparison is less affected than the levels.

## CAP1 — Capacity: how much capital the strategy can execute (declared 19 Dec 2026, before coding or running)

**Rules frozen:** same universe (nse_dyn, NSE prices, delist 10d), ranking, vetoes, 20% stop, X3, 10 names
at 10%, cap 10, tax, costs + slippage (30 + 25 bps), dates 2007-02-02 to 2026-07-17. Only execution
capacity varies.

**Capacity model:**
- An order's daily capacity = participation % × the LOWER of (a) that day's full-day traded value
  (close × volume) and (b) the stock's median daily traded value over the 20 sessions before the
  decision Friday. NSE bhavcopies have no intraday volume, so the first-hour volume the review
  suggested cannot be tested.
- **Buys:** fill up to capacity on the Monday (partial fill); the unfilled part is dropped, not
  carried into later days. A capped order below one share is skipped.
- **Sells** (rank exits, stops, delisting, owner's choice to cap them too): sell up to capacity on
  the trigger day at that day's fill; the rest sells on the following sessions at each day's open
  (less slippage), up to capacity each day, until done. A position still being sold stays exposed
  to the market.

**Grid (15 runs + SIP):**
- Capital Rs 10 L, 50 L, 1 Cr, 5 Cr: each at participation 1%, 2.5%, 5%, plus each capital
  uncapped (the current model, for reference).
- SIP path: Rs 1 L + Rs 1 L/month (SIP1 method A) at 1%.
- Start S1 (2007-02-02). The size of the question doesn't justify 5 start dates yet.

**Measured:** CAGR, worst fall, the share of planned buy value left unfilled, partial and skipped buy
counts, days taken to complete sells, average idle cash, turnover, the largest order as a % of daily
traded value, and executed final capital.

**Headline:** 1% participation, partial fills, full costs, no carry-forward of unfilled buys.

**Maximum capital (owner's choice: moderate):** the highest tested capital where, at 1% participation:
1. CAGR is no more than 2.0 points below the Rs 10 L capped run, AND at least 3.0 points above the
   MidSmall400 TRI;
2. the worst fall is no more than 3.0 points deeper than the Rs 10 L capped run;
3. unfilled buys are under 20% of planned buy value.

If Rs 10 L itself fails, the strategy has no demonstrated capacity even at Rs 10 L. The SIP path
passes if its yearly capped results stay within the same limits up to the year its corpus first
exceeds the maximum capital; that year is reported as the point to stop adding money.

**CAP1 amendment (19 Dec 2026, after an external review, BEFORE any CAP1 run; no results seen):**
- *Direction of the hindsight.* The cap uses min(that day's full traded value, prior 20-day median).
  The minimum can only shrink an order, so day volume makes the cap stricter, not looser; a
  prior-median-only cap would be looser. What is optimistic is the **price**: an order up to the
  cap fills entirely at Monday's open, with no market impact for trading through the day.
  CAP1's maximum capital is therefore reported as **a preliminary upper bound**.
- *Impact sensitivity (added).* Each capital at 1% participation is re-run with slippage 50 bps
  instead of 25 bps (4 runs, ids `CAP1-<cap>-P1-S50`). 50 bps covers the first live reading
  (buys 0.38% above the Yahoo open). The maximum capital must pass the rule under BOTH slippages.
- *Extra pass gates (added).* For a capital to pass, also: no sale still being sold at the end of
  the run, and the worst sell takes no more than 10 sessions to complete.
- *Unfilled measure.* Counts every rupee the cap removes (an order never exceeds its cap); a
  "partial" buy is one cut by at least 1%.
- *Not the live rule.* A capped buy becomes an undersized position, whereas the live plan defers an
  order that can't be filled in full. CAP1 measures execution capacity, not a live-identical rule.
  Only the main buy path, rank exits and stops are capped; SIP top-ups, RED trims, Renko and
  re-entry buys are not, and none of them is used in this grid.
- *SIP path, precise.* `CAP1-SIP-P1` is compared with the uncapped `SIP-A-S1` (same start and
  deposits): XIRR after exit tax, NAV CAGR, NAV worst fall and unfilled %. The year to stop adding
  money is the first year-end at which the SIP account (rupee equity) exceeds the maximum capital
  from the lump-sum grid.

**CAP1 amendment 2 (19 Dec 2026, after a second review, BEFORE any CAP1 run; no results seen):**
- *Bug fixed:* a capacity-limited exit used to free its slot at once, so a replacement could be bought
  while the old shares were still held, pushing the portfolio past 10 names or a sector cap. Now a
  position still being sold keeps its slot and sector until it is gone. On the Monday an exit only
  part-fills, one of that week's lowest-ranked buys is dropped per unfinished exit (counted as
  `buys_blocked_by_unfinished_exits`; `max_positions` is reported). A test confirms that without the
  fix a 3-slot portfolio reached 4 names.
  **Superseded by amendment 3:** buys are no longer dropped lowest-rank-first; the blocked buys are
  chosen by the combined slot, sector and microcap re-fit against the actual Monday holdings.
- *Sell gate tightened:* the hard pass gate is now **every sell completes within 5 sessions** (one
  weekly cycle), replacing 10; completion within 10 sessions is reported for information only. No
  sale may still be open at the end of the run.
- *Ceiling:* ₹5 Cr is the largest capital tested. If ₹5 Cr passes, the result is "at least ₹5 Cr,
  provisionally", never extrapolated above it.
- 50 bps remains a flat stress: it doesn't model impact rising with order size, or stressed
  liquidity.

**CAP1 amendment 3 (19 Dec 2026, after a third review, BEFORE any CAP1 run; no results seen):**
- *Second bug fixed:* dropping the lowest-ranked buy kept the position count right, but could still
  breach the sector or microcap cap. For example, a part-sold Auto exit plus an Auto replacement
  makes 4 Auto names when the dropped buy was IT. Now, every Monday of a capacity run, the week's buys
  are re-fitted with the real cap rules against the ACTUAL Monday holdings (including positions still
  being sold), so slots, the sector cap and the microcap cap hold together.
- *Measured on the Monday book* (right after buys, so a breach that clears before Friday is still
  seen): `max_positions_after_buys`, `max_sector_count`, `max_microcap_count`. Extra pass gate:
  none of them exceeds its cap (10 names, 3 per sector, 4 microcaps).
- Tests: a slot case, a same-sector case and a same-microcap case. With the re-fit switched off,
  all three fail (4 names in 3 slots; 2 names in a 1-per-sector cap); with it on, all three pass.

**CAP1 results (run 19 Dec 2026, 20:00–21:43 IST; rule applied exactly as declared + amendments 1–3):**

| Run (1% participation) | CAGR | Worst fall | Unfilled buys | Worst sell (sessions) | Open at end | Caps (10/3/4) |
|---|---|---|---|---|---|---|
| ₹10 L, 25 bps | 19.96 | −59.49 | 8.4% | **22** | none | held |
| ₹10 L, 50 bps | 17.60 | −60.14 | 5.1% | **16** | none | held |
| ₹50 L, 25 bps | 15.56 | −57.57 | 28.9% | 45 | BBOX | held |
| ₹50 L, 50 bps | 14.54 | −58.39 | 25.9% | 45 | BBOX | held |
| ₹1 Cr, 25 bps | 12.52 | −54.10 | 36.4% | 26 | BBOX | held |
| ₹1 Cr, 50 bps | 12.02 | −53.39 | 34.8% | 45 | BBOX | held |
| ₹5 Cr, 25 bps | 7.67 | −32.32 | 65.3% | 28 | BBOX | held |
| ₹5 Cr, 50 bps | 7.27 | −32.92 | 64.3% | 28 | BBOX | held |

MidSmall400 TRI 14.18 (pass line 17.18). Uncapped reference: 19.87–19.88 at every capital.
2.5% / 5% rows: ₹10 L 19.71 / 20.30; ₹50 L 17.88 / 19.95; ₹1 Cr 16.38 / 17.88; ₹5 Cr 10.18 / 12.52.

- **Verdict under the declared rule: no capital passes, not even ₹10 L.** ₹10 L meets every gate except
  the sell gate: its worst sale took 22 sessions (16 at 50 bps) against the 5-session limit.
  By the declared wording, "the strategy has no demonstrated capacity even at ₹10 L".
- Without the sell gate (information only, NOT the rule): ₹10 L would pass at both slippages (at 50 bps
  only 0.42 points above the TRI line); ₹50 L fails on CAGR (−4.4 points), unfilled buys (28.9%) and
  an unfinished sale.
- Note: the ₹10 L run itself grows to ₹3.5 Cr (25 bps) / ₹2.4 Cr (50 bps) by 2026, so its later years
  already trade crore-size orders against the real liquidity of those years.
- Consistency check: results depend only on capital ÷ participation. ₹10 L at 1% equals ₹50 L at 5%
  (8.41% unfilled, 67 partial buys in both); ₹50 L at 2.5% equals ₹1 Cr at 5%; ₹1 Cr at 1% equals ₹5 Cr at 5%.
- **SIP path** (`CAP1-SIP-P1` vs `SIP-A-S1`): XIRR after exit tax 14.59% vs 23.13% uncapped (index SIP
  15.80%); NAV CAGR 12.60 vs 19.57; NAV worst fall −56.94 vs −56.78; unfilled 39.5%; BBOX still being sold
  at the end. No maximum capital passed, so there is no stop-adding year; the account passed ₹10 L
  already at the end of 2007 (₹15.3 L).
- Not yet known: which sales took more than 5 sessions, and why (thin stocks, suspensions, or
  near-delisting). Only the maximum and the average (1.23 sessions at ₹10 L) are recorded.
- This is a preliminary upper bound (fills at the open with no intraday impact). No rule changes follow
  from it, because the rules are frozen.

**CAP1 slow-sales diagnostic (19 Dec 2026, re-runs `CAP1D-*`, identical CAGR/worst fall to CAP1; engine
now lists every sale over 5 sessions in `capacity.slow_sells`; day-by-day rebuild in
`research/slow_sales_report.py`, output `research/slow_sales_report.out`):**

₹10 L at 1% had **3 slow sales in 19.5 years** (same 3 at 50 bps):

| Sale | Reason | Sessions (25 / 50 bps) | Cause | Price while selling | Cost vs selling all on trigger day |
|---|---|---|---|---|---|
| HUBTOWN, 13 Apr 2009 | stop | 7 / 7 | **lower-circuit lock**: high = low at −5% every day | −26.5% | −13.3% (−₹8.8k) |
| YAARI, 25 Sep 2018 | stop | 6 / 6 | **lower-circuit lock** (NBFC crash), 7 of 8 days locked | −22.6% | −12.1% (−₹48.6k) |
| INDOSTAR, 13 Jul 2020 | rank exit | **22 / 16** | **ordinary thin trading**: no locks, gaps or zero-volume days; day value ₹12–40 L vs ₹164 L prior median | −10.4% | −4.1% (−₹19k) |

- No suspensions, missing market days, zero-volume days or delistings in any slow sale; no stock's bars end
  within 60 days. Removing suspended/delisted cases therefore changes nothing: INDOSTAR alone fails the
  5-session gate (22 sessions).
- The 2 circuit-lock cases are real tail liquidity risk, and the model is optimistic there: it lets 1% of
  the printed volume sell at the locked price; in a real lock a seller may get nothing.
- Total modelled cost of the slow sales: about ₹76k over 19.5 years (YAARI ≈1% of the portfolio then). Directional only: stop quantities are estimated and lock-day fills are optimistic.
- ₹50 L: 10 slow sales (7 ordinary thin exits of 6–8 sessions, INDOSTAR 45, HUBTOWN 24). The open BBOX sale
  is an **end-of-data artifact**: its stop hit on the last day (17 Jul 2026) and needed only 1.2 days of
  capacity. ₹50 L fails anyway on CAGR and unfilled buys.
- Reconstruction check: the rebuild matches the engine's sessions and end dates for all ₹10 L sales; for
  the larger ₹50 L HUBTOWN sale it ends earlier than the engine (quantity is estimated), so the ₹50 L rupee
  figures are approximate.
- **CAP1 verdict unchanged** (declared rule). Whether a documented exception (e.g. circuit-locked or
  thin-liquidity exits) makes ₹10 L acceptable is an owner decision; any stress variant must be declared
  before it is run.

## CAP2 — Lower-circuit lock sensitivity (declared 19 Dec 2026, revised and approved 20 Dec 2026)

**Question:** can the capacity result tolerate lower-circuit lock reality, when a sale gets zero volume
until the stock opens?

**Status and limits (binding):**
- CAP2 is a separate lock-risk sensitivity. It **cannot overturn CAP1**. CAP1's "no capital passes the
  declared rule" remains the governing result.
- The aim is to understand lock liquidity, not to create a retroactive ₹10 L exception.
- No CAP2 parameter may be changed after its results are seen.
- **Not blind:** CAP2 is declared AFTER the CAP1 slow-sales diagnostic was seen (HUBTOWN and YAARI locks,
  INDOSTAR 22-session thin exit). Because of INDOSTAR, ₹10 L is expected to fail the overall gate below
  on the thin-exit leg. The new information is the lock leg.

**Baseline:** CAP1 `CAP1-10L-P1` (₹10 L, 1% of min(day traded value, prior 20-day median), sells capped,
all frozen rules, 2007-02-02 to 2026-07-17). Buys are unchanged from CAP1.

**Lower-lock proxy (sells only):**
- A *lower-lock proxy session* is one where high = low and close < the previous close, or volume is zero.
  This is a strong proxy, not proof of an exchange circuit lock; reports say "lower-circuit proxy".
- On a proxy session: zero executable sale volume, the position stays exposed, no price improvement assumed.
  Selling starts on the first unlocked session and continues on each later unlocked session, up to capacity.
  A re-lock pauses the sale.
- A stop or rank exit triggered on a proxy session waits; it is not filled at the stop price.

**Slippage (primary CAP2):** flat, as in CAP1: 25 bps, and 50 bps in the stressed run. No time-dependent
term.

**N, defined exactly:** N = 5. The first unlocked selling session counts as session 1; each later unlocked
session adds 1; proxy sessions add nothing.

**Measured per sale:** exit reason; trigger date; sessions from trigger to completion; proxy sessions;
unlocked selling sessions; price path; cost against selling all at the trigger-day fill.
Sales are tagged **lock** (at least one proxy session) or **thin** (none) and reported separately.

**Grid:** ₹10 L at 1%, at 25 bps and 50 bps (2 runs).

**Pass (each run, all must hold):**
1. Duration: every sale completes within N = 5 unlocked selling sessions.
2. End of data: a sale still open at the data endpoint is **incomplete and not eligible for the duration
   test**, unless it has already used more than N unlocked sessions, which fails gate 1. Its number of
   available unlocked sessions is reported, and it stays in all portfolio metrics (marked to market).
3. CAGR at least 3.0 points above the MidSmall400 TRI (≥ 17.18).
4. CAGR no more than 2.0 points below the matching CAP1 ₹10 L run (≥ 17.96 at 25 bps; ≥ 15.60 at 50 bps).
5. Worst fall no more than 3.0 points deeper than the matching CAP1 ₹10 L run (≥ −62.49 at 25 bps;
   ≥ −63.14 at 50 bps), and unfilled buys under 20%.
6. Position, sector and microcap caps never exceeded on a Monday book (10 / 3 / 4).

**Two verdicts reported:**
- (a) **Lock-only:** gates 2–6 as written, with gate 1 applied only to lock-tagged sales. All
  portfolio-level CAGR, worst fall, unfilled-buy and cap metrics are still reported.
- (b) **Overall:** all gates on all sales.

A capital that can't finish selling within N unlocked sessions after a lock opens fails CAP2.

**CAP2b (optional, separately labelled sensitivity; not part of the primary verdict):** the same 2 runs with
time-dependent slippage: base on the first unlocked selling session, +10 bps for each further unlocked
selling session of the same sale (2nd = base + 10, 3rd = base + 20, …), no cap. The +10 bps step has no
evidence behind it. CAP2b reports the same metrics and verdicts, labelled CAP2b, and never replaces CAP2.

**Revision 1 (20 Dec 2026, after review, before approval, no code or runs):**
- +10 bps/day moved out of the primary test into the optional CAP2b.
- "Locked session" renamed "lower-lock proxy".
- The lock-only verdict and N defined exactly.
- Unfinished end-of-data sales are not eligible for the duration test, rather than failed.

**Approved 20 Dec 2026 (owner):** CAP2 primary (2 runs) and CAP2b as an optional sensitivity (2 runs).
CAP2 is a sensitivity study, not evidence for a higher capital limit. CAP1 stays the governing result,
CAP2 is reported separately, and it can't be turned into a ₹10 L exception. Incomplete end-of-data
sales stay marked to market.

**Execution details (declared 20 Dec 2026, after approval, before any code or run):**
- *Proxy judged without look-ahead:* each session is classed from its own bar (high, low, close, volume)
  and the previous bar's close only.
- *Trigger, unchanged from CAP1:*
  - A stop triggers on the first session whose low ≤ the stop price. A proxy session can trigger a stop,
    because its single printed price is its low.
  - A rank or RED exit triggers on the Monday after the decision Friday.
  - A delisting exit is not capacity-limited (as CAP1).
- *If the trigger session is a proxy session:* nothing sells on it, and the whole position waits for the
  first unlocked session.
- *If the trigger session is unlocked:* the CAP1 trigger fill applies (stop: the lower of the stop price
  and that day's open; rank or RED exit: Monday's open), up to that day's capacity.
- *Price on the first unlocked selling session after a lock, and every later one:* that session's open,
  less slippage, the same as CAP1 carry-over sessions. It is never the stop price, the trigger-day price
  or the lock price.
- *Capacity on an unlocked session:* the CAP1 rule unchanged: participation % × min(that day's traded value,
  the 20-session median to the decision Friday). It is zero on a proxy session.
- *Counting:* proxy sessions count only as `proxy_sessions`. Every unlocked session after the trigger counts
  as an unlocked selling session (day 1, 2, …), whether or not capacity allowed a share to sell.
- *CAP2b slippage:* on the k-th unlocked selling session, the reference price is multiplied by
  (1 − 10 × (k − 1) / 10,000) before the base slippage is taken.
- *Run ids:* `CAP2-10L-P1`, `CAP2-10L-P1-S50`, `CAP2b-10L-P1`, `CAP2b-10L-P1-S50`.

**CAP2 / CAP2b results (run 20 Dec 2026, 00:08–00:53 IST; rules exactly as declared and approved).
A sensitivity study only: CAP1 stays the governing result, and this is not evidence for a higher limit.**

| Run (₹10 L, 1%) | CAGR | Worst fall | Unfilled | Lock sales (max unlocked sessions) | Thin sales (max) | Open at end | Caps |
|---|---|---|---|---|---|---|---|
| CAP2, 25 bps | 18.89 | −59.49 | 7.2% | 12 (**6**, HUBTOWN) | 76 (**19**, INDOSTAR) | none | held |
| CAP2, 50 bps | **16.51** | −60.14 | 3.3% | 13 (**6**, HUBTOWN) | 57 (**13**, INDOSTAR) | none | held |
| CAP2b, 25 bps | 18.32 | −59.50 | 6.4% | 12 (**6**, HUBTOWN) | 75 (**19**, INDOSTAR) | none | held |
| CAP2b, 50 bps | **16.51** | −60.15 | 3.3% | 13 (**6**, HUBTOWN) | 57 (**13**, INDOSTAR) | none | held |

Gates: TRI + 3 = 17.18; CAGR floor 17.96 (25 bps) / 15.60 (50 bps); worst fall ≥ −62.49 / −63.14; unfilled < 20%.

- **Lock-only verdict: FAIL in all 4 runs.** HUBTOWN (stop, 13 Apr 2009) needed 6 unlocked selling sessions
  after its 9 proxy sessions (N = 5). At 50 bps, CAGR 16.51 also fails the TRI + 3 gate.
- **Overall verdict: FAIL in all 4 runs** (also INDOSTAR thin exit, 19 / 13 sessions).
- At 25 bps the portfolio gates pass (CAGR 18.89, worst fall unchanged, unfilled 7.2%, caps held). The
  failure is the duration gate.
- **Cost of the lower-lock proxy:** CAGR 19.96 → 18.89 at 25 bps (−1.07 points); 17.60 → 16.51 at 50 bps
  (−1.09 points). CAP2b's +10 bps/session costs a further 0.57 points at 25 bps and nothing visible at 50 bps.
- The proxy found 12–13 lock-tagged sales against CAP1's 2. Most finished on the first unlocked session.
  The risk is mostly **price collapse while locked**, not slow selling after the lock opens:
  - CASTEXTECH (rank exit, Jul 2015): 50 proxy sessions; locked at −5% almost daily, 280.70 → 17.15 (−94%).
  - SHREEASHTA (stop, Nov 2010): 33 proxy sessions, 29.45 → 4.90 (−83%).
  - Both are real, verified in the NSE bars: no zero-volume days, and high = low on almost every day.
  - CAP1 sold both at the locked prices; that was optimistic.
- Not affected by capital: these locks would hold any position size, so they are a strategy tail risk
  (microcap pump-and-dump style collapses), not a capacity limit.

## TAIL1 — Lower-lock tail risk of full-sized positions (declared 20 Dec 2026, approved 20 Dec 2026 with clarifications 1–2)

**Question:** with the live rule's full-sized positions (no volume cap on buys), how large and how frequent
are the losses when a position meets a lower-lock proxy on exit?

**Status and limits (binding):**
- **Diagnostic sensitivity, not validation.** Not blind: SHREEASHTA (≈9% position, −83% after trigger,
  ≈−7% of the portfolio) and CASTEXTECH are already known from CAP2.
- TAIL1 quantifies the risk. It can't be used to declare the risk solved, and it changes no rule (frozen
  since 19 Dec 2026).
- It has no pass/fail. No TAIL1 setting may be changed after its results are seen.
- Its results are reported separately from CAP1/CAP2. Full-position and volume-capped results are never
  mixed: CAP2 remains the volume-capped reading.

**Setup:** ₹10 L, all frozen rules (nse_dyn, NSE prices, X3, 10 names, 20% stop, tax, costs 30 bps),
2007-02-02 to 2026-07-17.
- **Buys:** full intended size, no volume cap (the live rule).
- **Sells:** no volume cap on unlocked sessions.
- **Lower-lock proxy, exactly as CAP2:** high = low and close < the previous close, or zero volume, judged
  from that day's bar and the previous close only.
  - Zero selling on a proxy session; the position stays exposed.
  - The whole remaining position sells at the open (less slippage) of the first unlocked session.
  - A stop triggers on the first session whose low ≤ the stop. On an unlocked trigger day it fills at the
    lower of the stop and that day's open (the gap-through price is executable). On a proxy day it doesn't
    fill.
  - A rank exit triggers on the Monday open, and waits if Monday is a proxy session.
  - Delisting exits are as in CAP1.

**Runs (4):**
| Id | Lock proxy | Slippage |
|---|---|---|
| `TAIL1-CTRL` | off (current backtest model) | 25 bps |
| `TAIL1-LOCK` | on | 25 bps |
| `TAIL1-CTRL-S50` | off | 50 bps |
| `TAIL1-LOCK-S50` | on | 50 bps |
The CTRL runs isolate the lock effect: LOCK − CTRL.

**Measured (each run; rank, stop and delisting exits reported separately):**
1. Per position: entry date, price and value; trigger date and reason; trigger reference (the stop price for
   stops, the Monday open for rank exits); proxy sessions waited; exit date and price.
   - **Return from entry:** realised, after costs.
   - **Loss after trigger:** exit price ÷ trigger reference − 1.
   - **Portfolio hit:** (actual net exit proceeds − position value at the trigger reference) ÷
     trigger-day pre-exit portfolio equity (definition in clarification 1).
2. Largest return-from-entry loss, largest loss after trigger, and largest portfolio hit, each with the stock.
3. Counts and shares of all exits: stop hit; proxy lock on the trigger day; any proxy session before the exit.
   Return-from-entry worse than −20%, −50% and −80%; loss after trigger worse than −5%, −20% and −50%.
4. Lower-lock events per 100 exits (exits with at least one proxy session).
5. Distribution of portfolio hits from locked exits: each event, the yearly sum, the worst single event, and
   the worst 52-week sum.
6. Concentration: the most positions waiting on a proxy at the same time, and the worst combined portfolio hit
   in a single week.
7. Portfolio level: CAGR, worst fall, and the LOCK − CTRL difference in each.

**Clarifications (20 Dec 2026, from the approval review, before any code or run):**
1. *Portfolio denominator.* Trigger-day pre-exit portfolio equity = cash + every holding valued at the
   trigger day's open, before any sale that day. The exiting position is valued at its trigger reference.
   A holding with no bar that day uses its last close.
   - The numerator is the actual net exit proceeds (every tranche, after slippage and charges) minus the
     position's value at the trigger reference: quantity × the stop price for stops, or × the Monday open
     for rank exits.
   - A stop whose trigger day is unlocked and gaps below the stop has a trigger reference of the stop price,
     so the gap-through loss is counted in the hit.
2. *No RED exits.* Under X3 (`red_action = "tighten"`), a RED week tightens stops and blocks buys but creates
   no exits (checked in `engine.py`). Rank exits still run in RED weeks and are counted as rank exits. A
   `regime_red` category is kept only as a structural check and must be empty; a non-zero count is a bug.

**Engine work (after approval):** a capacity mode with no buy or sell volume cap but with the CAP2 lock
proxy, plus a per-exit log. CAP1/CAP2 behaviour stays unchanged, and tests are added before any run.

**TAIL1 results (runs finished 21 Dec 2026 01:24 IST; report `research/tail1_report.py` → `research/tail1_report.out`).
A diagnostic sensitivity only: no pass/fail, no rule change, not validation.**

**Data artifact found while checking (affects every NSE-price backtest):** AURUM (Majesco) "fell" from 985.65 to
12.20 on 23 Dec 2020. NSE's corporate-action record shows an **interim dividend of ₹974 per share, ex-date 23 Dec 2020**.
The price store is adjusted for splits and bonuses only, and the engine never credits cash dividends. So the
backtest books a −98% stop loss that a shareholder never had: −5.8% of the portfolio in TAIL1, in both CTRL and LOCK.
- A scan of all 23,253 NSE dividend records finds 38 ex-date gaps of ≥10% explained by a dividend. Only AURUM is
  above 30%; the next largest is 29.5%.
- More widely, no dividends are credited at all, which biases every backtest return downward (conservative).
- Not fixed: correcting it changes all historical results and needs a declared, owner-approved data fix.
  AURUM is flagged below and excluded from the "real" lock readings.

| Measure (₹10 L, full size) | 25 bps | 50 bps |
|---|---|---|
| CAGR, CTRL → LOCK | 20.19 → 18.82 (**−1.37**) | 18.16 → 17.11 (**−1.05**) |
| Worst fall, CTRL → LOCK | −59.28 → −59.28 (0.00) | −59.03 → −59.03 (0.00) |
| Exits (rank / stop / delisted / RED) | 386 / 226 / 2 / **0** | 383 / 229 / 2 / **0** |
| Exits meeting a lower-lock proxy | 12 (1.95 per 100 exits): 10 stops (4.4% of stops), 2 rank exits | same 12 |

Locked exits at 25 bps (portfolio hit = net proceeds − value at the trigger reference, ÷ pre-exit equity):

| Trigger | Stock | Exit | Proxy days | After trigger | Portfolio hit |
|---|---|---|---|---|---|
| 2010-11-29 | SHREEASHTA | stop | 33 | −85.2% | **−7.37%** |
| 2015-07-27 | CASTEXTECH | rank | 50 | −92.1% | **−7.28%** |
| 2020-12-23 | AURUM | stop | 1 | −98.0% | −5.81% (**artifact**: ₹974 dividend) |
| 2021-12-22 | TTML | stop | 2 | −14.2% | −3.92% |
| 2009-04-13 | HUBTOWN | stop | 9 | −38.6% | −3.64% |
| 2018-09-26 | DHANI | stop | 4 | −22.6% | −2.70% |
| 2021-06-29 | ATGL | stop | 5 | −23.5% | −1.92% |
| 2018-09-25 | YAARI | stop | 3 | −15.4% | −1.43% |
| 5 others | | | 1 each | −5% to −9% | −0.58% to −0.84% |

- **Worst real single-position portfolio hit: −7.37% (SHREEASHTA)**, against roughly −2% implied by a 20% stop on a
  10% position. Excluding AURUM, 3 real exits lost more than 50% from entry, all from locks.
- Worst 52-week sum of locked hits: −9.03% as reported, but that includes AURUM. Excluding AURUM it is −7.37%
  (SHREEASHTA alone; the next worst, 2021, is −7.13% from 4 events).
- Concentration: at most 2 positions waiting on a proxy at once (YAARI and DHANI, Sep 2018). Worst week −7.37%.
- CTRL (current model): no exits wait. AURUM aside, the worst post-trigger loss is a gap-through stop of 5–20%
  (5 stops at 25 bps).
- The CTRL–LOCK gap in CAGR (−1.05 to −1.37) is the long-run price of lock reality; the worst fall doesn't change
  because no lock coincided with the portfolio's worst fall.
- At 50 bps the locked list and hits are essentially identical: SHREEASHTA −7.35%, CASTEXTECH −7.28%.

## DIV1 — Cash-dividend correction (declared 21 Dec 2026; approved 21 Dec 2026 with clarifications 1–2)

**Why:** an accounting error, not a parameter choice. The price store is adjusted for splits and bonuses only,
and the engine never credits cash dividends. AURUM's ₹974/share interim dividend (ex-date 23 Dec 2020) is booked
as a −98% stop loss, and every other dividend is missing, which biases returns down.

**Status and limits (binding):**
- DIV1 can't change any strategy rule. It corrects accounting only.
- Rankings, filters, vetoes, stops and entries use exactly the same prices as now. Dividends never feed a
  decision. A stop that triggers on an ex-date gap still triggers, as a live stop would; only the cash is added.
- No-dividend controls are the logged runs. TAIL1-CTRL already reproduced HON-H2-X3 exactly under current code
  (20.19 / −59.28), and every DIV1 run is checked the same way with dividends switched off.
- AURUM alone can't approve the correction; the coverage report below must also be clean.
- No DIV1 setting may change after its results are seen.

**Source:** NSE corporate actions `nse_history/raw/nse_ca_all.json.gz` (23,253 dividend records, EQ series),
the file already used for split/bonus adjustment.

**Parsing (applied to every record):**
- *Cash distributions:* records whose subject contains "Dividend" (interim, final, special) are cash
  distributions. Others are ignored.
- *Amount:* the sum of the rupee amounts in the dividend clauses only ("Dividend … Rs X", "Special Dividend
  … Rs Y"). Amounts attached to Rights, Premium, Buyback, Bonus, Face Value or AGM text are excluded.
- *Invalid:* no amount can be parsed; the amount is zero; or the amount is ambiguous (several rupee figures
  that can't be tied to a dividend clause). Invalid records are reported, not credited.
- *Duplicate:* same symbol, ex-date and amount. Credited once; the extra copies are reported.
- *Matched:* the symbol has NSE bars within 5 sessions of the ex-date. Others are unmatched and reported.
- *Exceptional:* amount ≥ 10% and ≥ 30% of the prior raw close are flagged separately.
  - An event ≥ 30% is credited only if the raw ex-date open gap is at least half the amount (so a parsing
    error like "Rs.0125" can't create cash). Otherwise it is invalid and reported.

**Quantity and price basis:**
- The stored prices are back-adjusted for later splits and bonuses, so the engine's quantities are in adjusted
  shares.
- Credit per held share = recorded amount × the store's cumulative split/bonus factor at the ex-date (adjusted
  ÷ raw close on the session before the ex-date).
- Check: for AURUM and every exceptional event, the credit matches the raw ex-date gap within 10%.

**Entitlement and timing:** a holding held at the close of the session before the ex-date gets the dividend.
A position sold before then gets nothing; one bought on or after the ex-date gets nothing. The cash is credited
on the ex-date, goes to cash (earning the parking yield like any cash), and is never used to buy that stock.

**Tax (one model, primary):** dividend income is taxed at the engine's slab rate (30%, the rate already used for
parked-cash income), in the year received.
- This differs from capital-gains treatment: no LTCG/STCG and no exemption.
- It is conservative: before 1 Apr 2020, Indian dividends were tax-free to resident investors (DDT paid by the
  company). That historical regime is not modelled.
- Net cash credited = gross × (1 − 30%). Both gross and net are reported.

**Coverage report (before any backtest is interpreted):** records parsed; cash-dividend records; matched;
unmatched; invalid; duplicated; exceptional ≥ 10% and ≥ 30% (credited and rejected). Audit file (CSV), one row per
credited event per holding: symbol, record date, ex-date, amount, factor, adjusted quantity, gross credit, tax,
net credit, run id.

**Re-run set (14 runs with clarification 1; the controls are the logged runs):**
| DIV1 id | Control | What it is |
|---|---|---|
| `DIV1-H2-X3` | HON-H2-X3 | main honest X3 |
| `DIV1-H2-EX` | HON-H2-EX | exit-all control |
| `DIV1-CAP1-10L-P1` / `-S50` | CAP1-10L-P1 / -S50 | capacity, 25 / 50 bps |
| `DIV1-CAP2-10L-P1` / `-S50` | CAP2-10L-P1 / -S50 | lock sensitivity |
| `DIV1-TAIL1-CTRL` / `-LOCK` | TAIL1-CTRL / -LOCK | 25 bps |
| `DIV1-TAIL1-CTRL-S50` / `-LOCK-S50` | TAIL1-CTRL-S50 / -LOCK-S50 | 50 bps |
| `DIV1-SIP-A-S1` | SIP-A-S1 | SIP baseline (XIRR) |
| `DIV1-H2-X3-AURUM` | HON-H2-X3 | only AURUM's 23 Dec 2020 dividend credited: does AURUM alone explain the change? |
| `DIV1-H2-X3-OFF` | HON-H2-X3 | DIV1 code with dividends off: must reproduce 20.19 / −59.28 exactly |
| `DIV1-H2-X3-IMM` | DIV1-H2-X3 | sensitivity: net cash on the ex-date (clarification 1), never the headline |

**AURUM validation (first):** in `DIV1-H2-X3`, the AURUM position's net proceeds plus its dividend credit must
offset the booked "loss" to within slippage, costs and dividend tax.

**Reported (no pass/fail, no rule change):**
- for each pair: CAGR change, worst-fall change, and the year-by-year return change;
- total dividends (gross and net) and their share of final equity;
- the AURUM-only run against the full run;
- the effect on each major claim:
  - X3 vs exit-all;
  - the CAP1 verdict;
  - the CAP2 verdict;
  - TAIL1's lock cost and worst hit;
  - the SIP XIRR against the index SIP. The index benchmark is a TRI, which already includes dividends, so
    DIV1 makes the comparison like-for-like.
    *[Note added 21 Dec 2026, after the results; the declared wording is kept above: dividends are included on
    both sides, but tax treatment differs. The TRI reinvests them gross, while DIV1 credits them net of 30% tax.
    See DIV1 results.]*

**Clarifications (21 Dec 2026, from the approval review, before any code or run):**
1. *Payment timing.* NSE's ex-date gives entitlement, not the payment date. So:
   - On the ex-date the gross dividend is recognised in portfolio value as a **dividend receivable**, with the
     30% tax accrued against it at the same time, so equity rises by the net amount.
   - The net amount becomes deployable cash on the first session on or after **ex-date + 30 calendar days**.
   - Until then it earns no parking yield and can't fund any order.
   - A receivable still unpaid at the end of a run is counted in final equity (it is owed).
   - Sensitivity: `DIV1-H2-X3-IMM` credits the net cash immediately on the ex-date. It is reported separately and
     is never the headline. That makes **14 runs**.
2. *Entity matching.* An event is mapped to the price-store entity that was trading under that symbol on the
   ex-date, using the build script's entity spans (rename chains, and the `_D<yyyymm>` suffix for reused symbols),
   exactly as `structural_events` maps rights and demergers. The symbol text alone is never enough, so a reused
   symbol can't receive another company's dividend. An event with no entity trading under its symbol within 5
   sessions of the ex-date is unmatched and reported.
   - The dividend table is built once, by the build script, into `nse_history/dividend_events.csv`, with a status
     per record (credited / invalid / duplicate / unmatched / rejected-exceptional).

**Accounting basis of earlier results:** CAP1, CAP2 and TAIL1 stay valid only on their own (no-dividend)
accounting basis. Their DIV1 counterparts are reported beside them and don't replace them.

**Kept unchanged:** TAIL1's conclusion. The 20% stop is not a portfolio-loss ceiling: SHREEASHTA (2010) is a real
locked stop costing about 7.4% of the portfolio.

### DIV1 results (run 21 Dec 2026, 14/14 runs; report `research/div1_report.py` → `div1_report.out`)

**Coverage (`nse_history/dividend_report.json`):**
- 23,252 dividend records. The 23,253 quoted above included one misspelled "Divividend" record.
- 18,362 credited.
- 2,201 invalid: 2,182 have no rupee amount (mostly "%" of face value), 10 have several amounts, 6 share a
  clause with another action, and 3 are zero.
- 2,673 unmatched: 2,621 aren't in the store or have no bars, and 52 have no entity.
- 15 duplicates.
- 42 events of ≥ 10% and 8 of ≥ 30%. 1 ≥ 30% event was rejected (GENESYS "Rs.0125").
- The price files are unchanged (md5).

**Exceptional-event check:** 24 of the 41 credited ≥ 10% events match the raw ex-date gap within 10%. 17 don't;
the gap also contains that day's market move (for example NLCINDIA and BANCOINDIA, March 2020).
- The 17 are recorded as **unverified (gap mixed with the market move)**, not as passed validations.
- No held position was affected: none of the 17 is held in any DIV1 run, so no result depends on them. If one is
  ever held in a future run, it must be checked before that result is cited.
- The only ≥ 10% event held in any run is AURUM, and it passes (gap ÷ amount 0.9994).

**Reproduction:** `DIV1-H2-X3-OFF` = 20.19 / −59.28, identical to HON-H2-X3. Audit: 1,453 credited rows across
the runs, in `research/div1_audit.csv`.

**AURUM validation (`DIV1-TAIL1-CTRL`):**
- 910 shares, worth ₹8,96,942 at the 22 Dec 2020 close.
- The stop sale brought ₹11,041 and the dividend ₹8,86,340 gross (₹6,20,438 net).
- Proceeds + gross = +0.05% against the pre-ex value; + net = −29.60% (the dividend tax). It was −98.77%.
- Passes.

| Pair (control → DIV1) | CAGR | Worst fall | Dividends credited | Net received, % of final equity |
|---|---|---|---|---|
| HON-H2-X3 → DIV1-H2-X3 | 20.19 → **20.67** (+0.48) | −59.28 (same) | 123; ₹14.5 L gross, ₹10.1 L net | 2.6% |
| HON-H2-EX → DIV1-H2-EX | 18.58 → 19.23 (+0.65) | −53.31 (same) | 101; ₹11.8 L / ₹8.3 L | 2.7% |
| CAP1-10L-P1 | 19.96 → 20.43 (+0.47) | −59.49 (same) | 126 | 2.6% |
| CAP1-10L-P1-S50 | 17.60 → 18.65 (+1.05) | −60.14 (same) | 126 | 3.0% |
| CAP2-10L-P1 | 18.89 → 19.58 (+0.69) | −59.49 (same) | 125 | 2.8% |
| CAP2-10L-P1-S50 | 16.51 → 17.06 (+0.55) | −60.14 (same) | 121 | 3.2% |
| TAIL1-CTRL | 20.19 → 20.67 (+0.48) | −59.28 (same) | 123 | 2.6% |
| TAIL1-LOCK | 18.82 → 19.77 (+0.95) | −59.28 (same) | 120 | 2.6% |
| TAIL1-CTRL-S50 | 18.16 → 19.12 (+0.96) | −59.03 (same) | 123 | 2.8% |
| TAIL1-LOCK-S50 | 17.11 → 17.98 (+0.87) | −59.03 (same) | 120 | 2.9% |
| SIP-A-S1 | 19.57 → 20.18 (+0.61); **XIRR after exit tax 23.13 → 23.87** (index SIP 15.80) | −56.78 (same) | 121 | 2.5% |
| HON-H2-X3 → DIV1-H2-X3-AURUM (only AURUM) | 20.19 → 20.19 (+0.00) | −59.28 (same) | 1; ₹8.8 L / ₹6.2 L | 1.7% at the time |
| DIV1-H2-X3 → DIV1-H2-X3-IMM (sensitivity) | 20.67 → 20.76 (+0.09) | −59.28 (same) | 123 | 2.6% |

**Year-by-year change, DIV1-H2-X3 vs HON-H2-X3 (points):**
- Most years: +0.0 to +0.5.
- 2020: **+14.2**. AURUM is about 6.5 of these points (the AURUM-only run's 2020 year-end equity is 6.5% above the
  control).
- 2014: −3.7 and 2021: −0.3. Probably path effects of the kind traced below; **not traced trade by trade, so
  unverified**.

**Why AURUM alone ends at +0.00 CAGR (traced trade by trade; evidence `research/aurum_diff.out`, regenerated by `research/aurum_diff.py`):**
- To 12 Jan 2024 the AURUM-only run makes the same trades as the control, each about 6% larger.
- Week of 12 Jan 2024: both sell ASHAPURMIN.
  - The control buys IRFC.
  - The AURUM run **defers** IRFC for lack of cash. Its weekly log records `deferred: ['IRFC', 'NEWGEN']`.
  - The cause is the rule that defers a buy when cash is below 95% of a full position (`MIN_FILL_FRACTION`). Both
    runs are within about ₹5–6 k of that line.
- From there the holdings differ. In Feb 2024 the AURUM run takes 4 stops (IRFC, ELECTCAST, ASHAPURMIN, BSOFT; about
  ₹19 L) against the control's 1 (TARIL, ₹6 L), while the control's IRFC closed at +₹6.4 L. That erases the dividend gain by 2024 (end equity ₹3.621 Cr against
  ₹3.624 Cr).
- This is path dependence through an existing sizing rule, not a dividend bug.
- So the declared measure "AURUM's share of the change" is 0% by end CAGR. By the money it brought in 2020, AURUM
  is about half of that year's change. Judge AURUM's contribution by the trade-level and year-level evidence, not
  the end CAGR alone. The +0.00 doesn't invalidate the AURUM correction: the accounting entry is validated above.
- The same mechanism can flip ordinary outcomes elsewhere: a small cash difference near the 95% line changes which
  stock fills a slot.

**Effect on the major claims (reported only; nothing re-decided):**
- *X3 vs exit-all:* 20.67 vs 19.23 (+1.44; it was +1.61). Worst fall −59.28 vs −53.31, unchanged. X3 still leads on
  CAGR and still has the deeper fall.
- *CAP1 (₹10 L, 1% participation):* 20.43 and 18.65 at 50 bps, both above TRI + 3 = 17.18. The verdict rested on the
  sell-session gate, which dividends don't touch: max sell sessions are 24 and 17. The ₹10 L failure stands.
- *CAP2:* 19.58, and 17.06 at 50 bps, which is still below 17.18. Max unlocked sessions after a lock: 6 (N = 5).
  **Both verdicts still fail.**
- *TAIL1:*
  - The lock cost with dividends is −0.90 (25 bps) and −1.14 (50 bps), against −1.37 and −1.05 without them.
  - The per-exit hits are unchanged (the hit measure excludes dividends), so the worst real hit is still SHREEASHTA
    −7.37%.
- *SIP:* the XIRR after exit tax is 23.87 against the index SIP's 15.80. **Dividend-inclusive on both sides, but not
  perfectly like-for-like:** the TRI reinvests dividends gross, while DIV1 credits them net of 30% tax. (Review
  correction, 21 Dec 2026; this replaces the declaration's "like-for-like".)
- *Payment timing:* crediting the cash at once instead of after 30 days adds only +0.09 CAGR.

**Accounting basis:**
- The no-dividend results (CAP1, CAP2, TAIL1, N1/N2, SIP1, the honest set) stay in the record on their own basis.
- **DIV1 is the dividend-inclusive accounting basis from 21 Dec 2026.** The no-dividend runs stay documented as its
  controls.
- Dividend-inclusive CAGR is about +0.5 to +1.0 points higher across the set.
- Worst falls are unchanged in every pair.
- **The uplift isn't pure accounting.** Once paid, dividend cash funds later positions, so it can change later trades
  (AURUM/IRFC above). The DIV1 figures are *dividend-inclusive strategy returns with realistic deployable cash*, not
  the old returns plus the dividends credited. The declaration's "dividends never feed a decision" holds for
  rankings, filters, stops and entries. Paid cash affects sizing and the 95% fill check, like any cash.
- Tax is conservative before 1 Apr 2020: 30% is applied across all history, though dividends were then tax-free to
  residents. That understates the earlier dividend returns.

**Renko trials invalid (found 19 Dec 2026):** the Renko exit in `_apply_stops` replayed a holding's
earlier closes only inside the zero-brick branch, so a normal brick restarted from the entry price
every week. T6A-renko-5pct-2rev, T6B-renko-10pct-2rev and T6C-renko-2atr-2rev were run with this bug,
so their results don't measure the declared rule. The engine is fixed and tested; the trials have
not been re-run (Renko was rejected and the rules are frozen).
