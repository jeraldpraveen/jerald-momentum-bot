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

**Renko trials invalid (found 19 Dec 2026):** the Renko exit in `_apply_stops` replayed a holding's
earlier closes only inside the zero-brick branch, so a normal brick restarted from the entry price
every week. T6A-renko-5pct-2rev, T6B-renko-10pct-2rev and T6C-renko-2atr-2rev were run with this bug,
so their results don't measure the declared rule. The engine is fixed and tested; the trials have
not been re-run (Renko was rejected and the rules are frozen).
