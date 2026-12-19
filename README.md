# Momentum Workbench

A weekly momentum-rotation **decision and journaling workbench** for Indian
mid/small/microcaps, implementing the frozen Master Momentum Specification
v2.4 (see [Strategy.md](Strategy.md)).

**It is not an execution engine.** It does not poll the market, place orders,
or cancel GTTs. It computes decisions, produces a by-hand Monday plan, and
keeps the ledger and journal. You trade manually; broker integration waits for
promotion, which the spec puts no earlier than 29 January 2027 (twelve
consecutive shadow Fridays from the 2026-11-13 cycle).

---

## What it does

Each Friday after the close you walk eight gated steps. Nothing auto-advances —
running a step computes a preview, and *advancing* is a separate, explicit act
that commits changes to the ledger and journal.

| # | Step | What it decides |
|---|------|-----------------|
| 1 | **Regime Gate** | Weekly Supertrend (1, 2.5) on NIFTY 500 → GREEN or RED. RED skips scan/rank/veto, writes the journal, and terminates. Another index can be run, but its decision is flagged *untested*. |
| 2 | **Jerald Score** | Ranks the two Rulebook indices (the default) by a risk-adjusted momentum score. The formula is **frozen** (v2.3): it is shown, not edited, and the API refuses any other. A name whose latest price is over 7 days old is not ranked. |
| 3 | **Portfolio Audit** | Flags holdings ranked worse than 50, or dropped from the universe, for Monday exit. A holding that could not be priced, or that the scan's own filter excluded, is kept and reported as *not audited*. |
| 4 | **Fundamental** | Ranks 1–15 only: pending structural action, listed < 12 months. Promoter pledging is shown as information only (retired as a strike in Spec v2.7); interest cover was retired in Spec v2.6. |
| 5 | **Technical** | Price below the 50-DMA, more than 30% above the 20-DMA, or RSI(14) > 82. |
| 6 | **Risk Caps** | Max 3 per sector, max 4 microcap; fills up to 10 slots (v2.8). Unfilled slots stay in cash. |
| 7 | **Journal** | Writes the week's permanent record — ranks, exits, buys, strike-outs with cited reasons. |
| 8 | **Monday Plan** | Liquidations first (per ticker: cancel that GTT, then sell), then buys at ~10% with stops at fill × 0.80. Undeployed cash is **parked in a liquid or overnight fund** — all proceeds on a RED week — and the plan says how much to redeem before a GREEN week's buys. |

The veto ladder (4–6) is **eliminate-only** and sequential. A check that cannot
be verified from data is marked *unverified* and **passes with a flag** — a
missing number is never a strike.

## The UI

Four tabs:

- **Portfolio** — the holdings ledger, editable; capital deployed, market value,
  unrealised P&L, open risk, per-position LTP and P&L.
- **Friday Ritual** — the eight steps as an accordion, with per-step status.
- **History** — past cycles, read-only, with a clickable stage ribbon that
  replays what each step decided.
- **Backtest** — the research module (below). Entirely separate flow and data.

## Backtest

Replays the strategy over history using **the same rules the live ritual runs**.
Both callers import `app/domain/strategy/`, a pure core with no I/O, so research
provably tests the code you trade. A test (`test_strategy_core_has_no_io`) walks
the AST and fails if that core ever imports a service, repository or router.

Runs execute on a background thread — start one, poll for progress, leave the
tab. Its data lives under `app/data/backtest/` and can never touch the live
ledger, cycles or journal (also enforced by a test).

**After tax, against a total-return benchmark (v2.3).** A run settles capital-gains tax
inside the simulation by default — short-term 20%, long-term 12.5% above
₹1.25 lakh a year, parked-cash income at 30%, losses set off and carried
forward — and reports both sides *sold on the last day*, so the strategy's
deferred gains and the benchmark's are taxed alike. Idle cash earns a fixed
6.5% by default, standing in for the liquid fund the live rule parks it in.

The benchmark defaults to the regime index, which is a **price** index. For the
comparison that matters, download the NIFTY MIDSMALLCAP 400 **Total Returns**
history from niftyindices.com (Reports → Historical Data → Total Returns Index)
and save it as `src/backend/app/data/backtest/benchmarks/midsmall400_tri.csv`,
then pick it in the run form. NSE blocks automated downloads, so this one step
is manual. `GET /api/backtest/benchmarks` lists what is available.
The benchmark must cover every weekly mark in the selected window; a run with
missing benchmark weeks fails instead of comparing different periods. Strategy
and benchmark curves begin at the same starting capital and dates. A TRI is a
theoretical index, not an actual fund: expenses and tracking differences remain.

**Stress-testing the frozen plan.** Use the Backtest form to run the same
universe (`midsmall400+microcap250`), dates, formula, regime, capital,
total-return benchmark and tax settings several times, changing only:

| Scenario | Costs per trade | Slippage per fill | Cash yield per year |
|---|---:|---:|---:|
| Baseline | 30 bps | 25 bps | 6.5% |
| Worse execution | 30 bps | 100 bps | 6.5% |
| Higher costs and execution | 100 bps | 100 bps | 6.5% |
| Lower parking yield | 30 bps | 25 bps | 0% |

These are illustrative assumptions, not forecasts or tested limits. Compare
after-exit-tax CAGR, drawdown, turnover and unfilled orders across runs; more
costs need not make every individual path monotonic as trades and sizing change.
Slippage also applies to stop fills. The Weeks view lists orders not filled
because the execution-day open was unavailable. Never substitute a previous
close for an execution price. If an exit cannot be filled, planned buys are
blocked for that week rather than exceeding portfolio caps. Older saved runs
were not recomputed after these fixes and should not be compared as if they were.

**Stated limitations**, reported with every run:

- **Survivorship bias** — a universe is today's index membership applied to all
  of history. Names that were delisted or demoted are absent, which flatters
  returns.
- **The fundamental veto is not simulated** — historical pledging and interest
  coverage are not obtainable. Per the data-safeguard, unverifiable checks pass.
- **Stop fills** use `min(stop, day's open)` less slippage. Daily bars cannot
  determine whether the stop was active when the low occurred, and actual gaps,
  halts, market impact and fills can be worse.
- Prices are yfinance adjusted closes, which differ slightly from NSE prints.
- **Tax uses today's rates for all of history**, without surcharge or cess.
- **A price-index benchmark excludes dividends** (roughly 1% a year), which
  overstates the strategy's lead — flagged on any run that uses one.
- The formula **sweep** is still pre-tax; it ranks formulas against each other,
  it does not estimate what you keep.
- Cached prices may contain vendor-tick repairs using surrounding observations;
  inspect data provenance before treating a run as a strict point-in-time test.

The **regime index — not the universe — limits how far back a run can go.**
`^CRSLDX` (NIFTY 500) reaches 2005; several others are ETF proxies that only
start at the fund's launch. The form warns before a run if your start date will
be clipped.

---

## Research findings (December 2026)

**Verdict: the live strategy stays frozen as it is.** That means the frozen formula, the Supertrend (1, 2.5) regime filter on NIFTY 500, the technical veto ON, the rank-50 exit, the 20% stop, 10% positions and the sector and microcap caps. 23 indicator trials found nothing that beat it.

**Method.** All runs use `midsmall400+microcap250`, are after tax with 30 bps costs and 25 bps slippage, earn 6.5% on idle cash, and are measured against the NIFTY MIDSMALLCAP 400 TRI.
- Trials were chosen on the **training window, 2006-07-28 to 2019-12-31**. Each was written into `research/trials_*.json` before it ran.
- **Every result is appended to `research/trial_log.jsonl`, failures included.** Never delete rows: the log shows how many ideas were tried before any one of them looked good.
- **2020–2026 was the holdout.** It was run exactly once, on the final candidate.
- To count, a trial had to beat the champion by more than about 2 points of CAGR, or match its return with a much smaller worst fall.
- Run trials from `src/backend`: `py -3.14 -u ../../research/run_trials.py ../../research/<trials>.json`.
- The research settings (`min_high_proximity`, `smoothness`, `ranking`, `sector_momentum`, `relative_strength`, `renko`, `cpr`, `fibonacci`, `apply_technical_veto`, `selection="random"`) are all off by default and never touch the live rules.

**Where the edge comes from.** These checks are on the full period, 2006–2026.

| Check | Result | Reading |
|---|---|---|
| Champion vs index | 18.8% vs 15.8% CAGR, worst fall −40.3% | Beats the index |
| 100 random-pick runs (same regime filter, caps, veto, exit rate) | median 9.5%, best 13.5% | **The ranking is the edge.** It beat all 100. |
| Regime filter off | 18.3% CAGR, worst fall **−58.9%** | **The regime filter is the crash protection**, not the return |
| Technical veto on vs off | 18.8% vs 19.4%; on the training window the veto-on run was slightly ahead | A tie. Kept **ON**: no change on noise |
| Stop sweep 5 / 10 / 15 / **20** / 25 / none | 12.9 / 16.8 / 17.3 / **18.8** / 18.5 / 19.5% | Tight stops hurt. The no-stop lead is noise plus survivorship bias, so **keep 20%** |

**Indicator trials (training window).** The champion made 12.5% CAGR, 0.69 Sharpe and −40.3% worst fall. Random picks had a median of 4.5%.

| Test | Idea | Best result | Verdict |
|---|---|---|---|
| 1 | 52-week high as a ranking, blended into the score, or as a filter | filter: 11.5%, −34% | Rejected: misses rebounds (2009: 41% vs 89%) |
| 2 | Smoothness: frog-in-the-pan (ID) and trend fit (R² ≥ 0.5) | R²: 11.7%, **−27%** | Best idea found. ID rejected as fragile |
| 3 | Residual momentum vs NIFTY 500 | 8.1%, −50% | Rejected: suits long-short large caps, not long-only small caps |
| 4 | R² + 52-week high; R² ≥ 0.4 | 10.1% / 12.2% | Combination rejected. R² is robust across 0.4–0.7 |
| — | **Holdout 2020–2026: champion vs R² ≥ 0.5** | **35.7% vs 34.4%** (index 21.2%); worst fall −18.0% vs −17.6% | **R² did not pass**: no smaller fall. Champion confirmed |
| 5 | Sector momentum (top half or third); Mansfield relative strength | 8.6% / 7.6% / 10.0% | Rejected: drops strong stocks in turning sectors |
| 6 | Renko exit (5% / 10% / 2×ATR bricks) vs the 20% stop; no-stop control | 11.2% / 13.3% / 13.0%; no stop 13.7% | No clear winner. Exits barely matter: rank exit and regime do the work |
| 7 | CPR (Monday open above the weekly CPR); Fibonacci zones | CPR 9.6%, −48%; Fib pullback **3.2%** | Rejected. Waiting for a pullback works against momentum |

**What 23 trials taught.**
1. The ranking formula is the edge, and no alternative ranking beat it.
2. The regime filter, not stock-level indicators, is what limits crashes.
3. Most rejected filters failed the same way: they block stocks bouncing back from a low, and those stocks drive the biggest years (2009, 2020, 2023).
4. R² was the only idea that helped. Over 2008–2009 together it still finished 5% behind, because its smaller crash loss was more than lost in the rebound. It was not adopted.

**Caveats.** Survivorship bias flatters every number above, and the recent holdout figures most of all. The holdout is now **used up**: any future idea has to prove itself by paper or live forward-walking, not on 2020–2026.

### Bull-year lag: diagnosis and Tests B1–B4

**The weakness.** The champion beat the index in only 12 of 21 years. It lags most in roaring bull markets:

| Year | Champion | Index |
|---|--:|--:|
| 2007 | +9% | +80% |
| 2021 | +13% | +56% |

It also lagged in 2009, 2010, 2014 and 2017.

**The diagnosis.** The lag comes from **regime whipsaws**. In 2007, 2010 and 2021 the Supertrend turned RED for 15–29 weeks on ordinary bull-market dips. That sold everything, and the stocks were bought back higher later. It is **not cash drag**: in GREEN weeks the system holds about 9 of 10 positions and keeps only about 5% in cash. (An earlier reading of "~20% idle cash" wrongly averaged in the RED weeks.)

**Trials** were declared in `research/trials_bull.json` and run on the training window 2006–2019. The champion there made 12.5% CAGR with a −40.3% worst fall.

| Trial | Change | CAGR | Worst fall | Verdict |
|---|---|--:|--:|---|
| B1 | Buy window ranks 1–25 instead of 1–15 | 12.5% | −40.3% | No effect: identical trades, because the window never limited buying |
| B2 | Technical veto keeps only the 50-DMA rule (no RSI or extension strikes) | 12.3% | −42.4% | Rejected |
| B3 | Slower regime filter, Supertrend (1, 3) | 11.7% | **−52.7%** | Rejected: still whipsawed (2007 −13%) and crashed deeper |
| **B4** | **On RED, sell half of each holding; top back up when GREEN returns** | **13.9%** | −47.3% | **Candidate** (see below) |

**B4 checked on the other years.** These ran in `research/trials_b4_check.json`. 2020–2026 is not a clean holdout, because those years were already seen for the champion.

| Period | Champion CAGR / worst fall | B4 CAGR / worst fall | Index |
|---|---|---|--:|
| 2006–2019 | 12.5% / −40.3% | **13.9%** / −47.3% | 12.5% |
| 2020–2026 | 35.7% / −18.0% | **38.4%** / −19.1% | 21.2% |
| Full 2006–2026 | 19.7% / −40.3% | **21.2%** / −47.3% | 15.5% |

B4 compared with the champion, year by year (%):

| Year | 2007 | 2008 | 2014 | 2017 | 2018 | 2020 | **2021** | 2022 |
|---|--:|--:|--:|--:|--:|--:|--:|--:|
| Champion | 9 | **−36** | 38 | 39 | **−11** | **95** | 13 | **10** |
| B4 | **23** | −44 | **56** | **75** | −18 | 80 | **52** | −2 |

**What B4 means.**
- It is the first of 29 trials to **improve return in both separate periods**: +1.5 points in 2006–2019 and +2.7 points in 2020–2026. Each gain is inside the noise band, but the same direction twice is real evidence.
- It fixes the whipsaw years (2021: +52% instead of +13%).
- It pays in **long bear markets**: 2008 fell −44% instead of −36%, and the worst fall goes from −40% to −47%. Survivorship bias means a live fall could be deeper still.
- In a sharp, short crash (COVID 2020) the worst fall barely changed. B4 gives up some V-shaped rebound upside (2020: 80% vs 95%) and lags slightly in choppy flat years (2022, 2025).
- Drawdowns are not symmetric: a −40% fall needs +67% to recover, but −47% needs +89%.

**Decision status.** Adopting B4 is a **risk-preference choice**, not a free improvement: roughly +1.5–2.5 points a year in exchange for a deeper fall in rare long crashes. The champion stays live, unchanged.

If B4 is adopted, the path is:
1. Paper-track it beside live trading through at least one RED period.
2. Then change the live Monday ritual: on RED, sell half of each holding; on the return to GREEN, top halved holdings back up to a full position. This needs code and tests in the live strategy.

The backtest knob is `red_action="half"` in `run_backtest`, and the partial sell is `Portfolio.trim`.

### Re-entry at the original entry price (Tests R1, R2)

**The idea.** After an exit, wait for the price to return to the original entry price, buy again, and hold with the 20% stop only. The aim was to stop missing stocks that recover after being sold, as CPPlus did in December 2026.

**Rules, declared before running** (`research/trials_reentry.json`, `trials_reentry2.json`):
- The anchor is the entry fill of the stock's last **ranked** buy. It never moves.
- After a loss the order waits for the price to climb back to the anchor. After a gain it waits for a dip back to it. It waits forever.
- Re-entries happen in GREEN weeks only, into spare slots, under the usual sector and microcap caps. New ranked picks come first.
- A re-entry has **no rank exit**: only the 20% stop and the RED exit apply.
- R2 is the same as R1, but a re-entry is armed only when the exit lost money.

| Trial | 2006–2019 CAGR / worst fall | 2006–2026 CAGR | Re-entries (2006–19) | Verdict |
|---|---|--:|---|---|
| Champion | **12.46%** / −40.3% | **19.68%** | — | — |
| R1: re-enter after any exit | 11.70% / −40.7% | 18.59% | 30; 14 won; 28 ended by RED | Rejected |
| R2: re-enter only after a loss | 11.79% / −39.5% | 18.42% | 25; 13 won; 23 ended by RED | Rejected |

**Why it fails:**
- Slots are usually full in GREEN weeks, so re-entries are rare: about 2 a year.
- With no rank exit, a re-entry holds its slot until RED and blocks a higher-ranked new pick. The re-entries made money on their own, but the system as a whole made less. This explanation is inferred from the trade log, not measured directly.

Missing a stock's rebound after selling it is a cost of the rank exit, and that cost is already inside the champion's numbers.

The engine knob is `reentry={"max_wait_weeks": None, "only_after_loss": bool}`.

### What to do on RED instead of selling everything (Tests X0–X3)

**Why.** Ten of the 17 trades that doubled were ended by a RED exit, not by the stock itself, and B4 showed that keeping some exposure on RED helps. These tests try the other ways to react to RED. They were declared before running in `research/trials_red.json` and run on the training window 2006–2019.

| Trial | Rule on RED | CAGR | Worst fall | Longest underwater | Sharpe | Verdict |
|---|---|--:|--:|--:|--:|---|
| Champion | Sell everything | 12.46% | **−40.3%** | 102 wk | 0.687 | Live |
| X0 (control) | No RED exit at all: 20% stop and rank exit only | **15.57%** | −58.9% | 143 wk | 0.690 | Rejected: falls too deep |
| X1 | Sell only holdings below entry price; no buys | 12.68% | −58.2% | 213 wk | 0.636 | Rejected |
| X2 | Freeze: sell nothing for the regime, buy nothing | 13.51% | **−62.1%** | 253 wk | 0.651 | Rejected |
| **X3** | **Raise each stop to 10% below that Friday's close** (only ever raised); sell nothing for the regime; buy nothing | **14.93%** | −45.2% | **102 wk** | **0.755** | **Lead candidate** |
| B4 (earlier) | Sell half | 13.94% | −47.3% | 104 wk | 0.731 | Candidate |

**What the control shows.** The RED exit costs about 3 points of CAGR (X0). It buys a much shallower worst fall (−40% against −59%) and a recovery time cut from 143 weeks to 102. The regime filter earns its place, but selling **everything** is too blunt.

**X3 robustness.** The pass rule was declared before running (`research/trials_x3_robust.json`): 8%, 12% and 15% must **all** beat 12.46% CAGR with a worst fall no deeper than −50%. **It passed.**

| Stop raised on RED to | 8% | **10%** | 12% | 15% |
|---|--:|--:|--:|--:|
| CAGR, 2006–2019 | 13.09% | **14.93%** | 13.91% | 15.03% |
| Worst fall | −44.3% | −45.2% | −46.7% | −46.3% |
| Sharpe | 0.692 | 0.755 | 0.701 | 0.746 |

The gain is not smooth: at 8% it is within the noise. The useful range is about **10–15%**.

**Full period 2006–2026.** This is context only, because 2020–2026 has already been seen. Yearly returns are computed from year-end Friday equity, so they can differ by a few points from the B4 table above.

| | CAGR | Worst fall | Sharpe | 2008 | 2014 | 2020 | 2021 | 2022 | 2024 | 2025 |
|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| Champion | 19.68% | **−40.3%** | 0.984 | **−36** | 38 | **91** | 13 | 9 | 26 | 2 |
| **X3 at 10%** | **21.63%** | −45.2% | 0.998 | −42 | **71** | 70 | 51 | **13** | 18 | **9** |
| B4 | 21.2% | −47.3% | **1.003** | −44 | 55 | 68 | **52** | −3 | **35** | −2 |

**B4 given the same robustness check.** The pass rule, declared first in `research/trials_b4_robust.json`, is the same as X3's.

| Share sold on RED | 25% | 50% (B4) | 75% |
|---|--:|--:|--:|
| CAGR, 2006–2019 | 14.05% | 13.94% | 14.05% |
| Worst fall | **−50.6%** | −47.3% | −46.3% |
| Sharpe | 0.697 | 0.731 | 0.750 |

B4's return is very stable, about 14% at every setting. But selling less on RED steadily deepens the worst fall, and at 25% it breaks the −50% limit. **B4 narrowly fails the declared rule; X3 passed it at all four settings.**

(The two 14.05% figures are a coincidence: the year-by-year paths and taxes differ.)

**After all tax**, including the exit tax on positions still open at the end (2006–2026; tax is paid on every sale throughout):

| | CAGR before exit tax | CAGR after exit tax |
|---|--:|--:|
| Champion | 19.68% | 18.66% |
| **X3 at 10%** | 21.63% | **21.58%** |
| B4 | 21.2% | 20.98% |
| Index, buy and hold | — | 14.79% |

The index figure is as computed in these runs.

**What X3 means:**
- **It fixes the bull-year lag:** 2021 +51% instead of +13%, 2014 +71% instead of +38%.
- It costs about 5 points of worst fall (−45% against −40%) and some V-shaped rebound upside (2020: +70% against +91%).
- **X3 and B4 are two forms of one finding: don't sell everything on RED.** They return about the same. X3 has a milder worst fall in both periods, a better Sharpe on 2006–2019, and it is easier to run live: raise the stop-loss (GTT) orders, with no selling and buying back.

**Decision status (superseded 9 Dec 2026: X3 adopted, see "X3 — the live RED rule" below).** At the time of these tests, the champion stayed live and X3 at 10% was the **lead candidate**, not yet adopted:
- the 2020–2026 holdout is already spent;
- more than 35 trials have now been run, so one lucky result is expected.

The adoption path:
1. Paper-track X3 beside live trading through at least one RED period. Each RED Friday, record each holding's X3 stop: the higher of its current stop and 10% below that Friday's close.
2. If it holds up, change the live RED ritual. That needs code and tests in the live strategy.

The engine knobs are `red_action="tighten"` with `red_tighten_pct`, plus `"freeze"` and `"losers"`. X0 uses `filter_id="always_green"`.

### Entry stop-loss level (Tests S1–S6, December 2026)

**Question.** Every buy gets a stop-loss 20% below its fill. Would a different level do better? The trials were declared before running in `research/trials_stop.json` and `trials_stop2.json`, on the training window 2006–2019. Each level was tested on X3 and, for the tighter levels, also on the champion.

**On X3:**

| Entry stop | CAGR | Worst fall | Sharpe | Trades | Win rate |
|---|--:|--:|--:|--:|--:|
| 5% | 10.40% | −52.1% | 0.58 | 616 | 23% |
| 10% | 12.46% | −50.3% | 0.65 | 394 | 36% |
| 15% | 14.03% | **−40.9%** | 0.72 | 330 | 44% |
| **20% (current)** | 14.93% | −45.2% | 0.76 | 306 | 48% |
| 25% | **15.60%** | −47.1% | **0.77** | 299 | 49% |
| 30% | 14.72% | −48.2% | 0.73 | 295 | 48% |
| No entry stop | 15.22% | −47.8% | 0.76 | 292 | 49% |

**On the champion:**

| Entry stop | 5% | 10% | 15% | **20%** | No stop (T6Z) |
|---|--:|--:|--:|--:|--:|
| CAGR | 5.99% | 9.13% | 10.61% | **12.46%** | 13.66% |
| Worst fall | −51.9% | −52.3% | −40.8% | **−40.3%** | −41.7% |

**What it shows:**
- **Tighter stops are worse at every step, on both versions of the system.** Momentum stocks swing 10–15% inside healthy uptrends. A 5% stop is hit by ordinary noise: 616 trades with a 23% win rate. The stock then recovers without you. Tight stops did not even reduce the worst fall: the 5% and 10% stops fell 50–52%.
- **From 20% upward the results form a flat plateau** (14.7–15.6%). The differences are noise: 25% beats 30%, and no stop also beats 30%, so there is no real trend. Wider stops give slightly deeper falls (−47% to −48%).
- Once a stock is held, the rank-50 exit does the selling; the stop only has to catch disasters.

**Verdict.** Keep the **20% entry stop**. It sits on the plateau without the deeper falls of wider stops. It also protects against what a backtest under-represents: fraud, sudden bad news, or a stock collapsing in a GREEN week. 15% is the only real alternative for someone who values a shallower worst fall over about 1 point a year. It was picked after seeing the results, so it is weaker evidence.

### X3 — the live RED rule (adopted 9 December 2026, Spec v2.6)

1. **GREEN weeks: unchanged.**
   - Buy ranks 1–15 that pass the veto and the caps, about 10% each.
   - The **entry stop-loss is 20% below the fill price** (GTT placed the same session).
   - Sell any holding ranked worse than 50.
2. **RED weeks: the only change.**
   - Sell nothing because of the regime, and buy nothing.
   - **Raise every holding's stop to 10% below that Friday's close**, if that is higher than its current stop.
   - The rank-50 exit still applies.
3. **Stops are never lowered.** Raised stops stay after GREEN returns, and each further RED Friday can raise them again.

On the backtest this is 14.93% CAGR in 2006–2019 against the champion's 12.46%, and 21.58% after all tax over 2006–2026 against 18.66%. The cost is a deeper worst fall: −45.2% against −40.3%, both in the 2008 crash. **Adopted** by the owner on 9 December 2026, effective from the 11 December 2026 ritual (Spec v2.6), after the stress battery and the veto re-tests below. Paper-tracking was skipped by the owner's decision, so the first live RED spell is the first real test.

**Stress battery** (`research/trials_stress.json`, 2006–2026 unless stated). Each scenario ran X3 and the old rule with identical settings. The pass rule, declared first: X3 ahead in at least 6 of 7 scenarios, above the index in all 7, and a worst fall at most 10 points deeper. **It passed 7 of 7.**

| Scenario | X3 CAGR | Old rule CAGR | Index | X3 worst fall | Old rule worst fall |
|---|--:|--:|--:|--:|--:|
| Costs and slippage doubled | **18.55%** | 16.55% | 15.5% | −45.6% | −41.5% |
| Every gain taxed 31.2% (business income) | **18.97%** | 17.38% | 15.5% | −45.9% | −40.5% |
| Start January 2008 | **20.81%** | 18.68% | 11.1% | −44.4% | −42.9% |
| Start 2010 | **22.40%** | 20.03% | 14.9% | −32.6% | −31.1% |
| Start 2014 | **24.47%** | 23.44% | 18.9% | −34.2% | −31.2% |
| Start 2018 | **23.92%** | 23.07% | 13.3% | −28.8% | −29.1% |
| Midsmallcap 400 only (no microcaps) | **18.09%** | 15.83% | 15.5% | −47.4% | −43.2% |

**Vetoes re-tested under X3** (`research/trials_veto_x3.json`). A veto was to be removed only if X3 without it was at least 1 point better in both periods with no deeper fall.

| Test | 2006–2019 | 2006–2026 | Verdict |
|---|--:|--:|---|
| X3 with the full technical veto | **14.93%** | **21.63%** | **Kept** |
| V1: technical veto off | 13.09% | 21.29% | Worse |
| V2: 50-day-average rule only | 14.03% | 21.54% | Worse |

Interest coverage ≥ 2 under X3 (V3) cost 5.3 points in 2019–2022 (35.85% against 41.10%) and 3.9 points in 2023–2026 (29.14% against 33.06%). The check was **retired** in Spec v2.6. Pledging and pending-action checks are kept by the owner's decision: they guard against rare disasters this survivorship-biased backtest cannot see.

**In the app** (`config.RED_ACTION = "tighten"`, `RED_TIGHTEN_PCT = 10`):
- On a RED Friday the regime gate previews each holding's new stop. Acknowledging it writes the stops to the ledger: only raised, never lowered, and never moved on a missing or stale close.
- The ritual then continues through scan and audit, skips the buy steps, and journals the raised stops.
- The Monday plan lists the GTT modifications before any rank exits.
- Setting `RED_ACTION = "exit_all"` restores the old sell-everything rule.

### Honest backtest: no survivorship bias (11 December 2026)

**Why it was needed.** Every result above used today's 650 index stocks for all of history. Stocks that later collapsed, merged or delisted were missing, which flatters returns.

**Data.**
- NSE daily bhavcopies, January 2006 to December 2026: 8.5 million rows and 4,707 symbols, plus NSE's corporate-action list.
- Built by `research/build_nse_universe.py` into the `nse_dyn` universe.
- **Universe rule:** reconstituted every March and September, like NSE's indices. Stocks are ranked by 6-month median traded value, and ranks 101–750 are in. Ranks 501–750 form the microcap sleeve.
- **Coverage:** 2,109 stocks were in the universe at some point, and **525 of them no longer trade**.
- **Price adjustment:**
  - Split and bonus ratios come from NSE's records. 99.1% of the 1,108 records are confirmed by the ex-date price gap.
  - 98 unrecorded actions (mostly demergers) are confirmed by the price itself.
  - Dividends are not added back, which makes these results slightly conservative.
- **What the old backtest was missing:** in 2007, yfinance had prices for only 244 of the 650 stocks it was meant to cover.

**Declared first.** The trials and pass rules were written before any run, in `research/honest_backtest_plan.md` and `research/trials_honest.json`. The window is February 2007 to July 2026, after tax, the same settings as above.

| Run | X3 CAGR | Old rule CAGR | X3 worst fall | Old rule worst fall |
|---|--:|--:|--:|--:|
| H0: yfinance prices, today's universe (as before) | 21.19% | 18.49% | −44.2% | −39.9% |
| H1: NSE prices, today's universe | 22.23% | 21.12% | −48.2% | −44.1% |
| **H2: NSE prices, point-in-time universe (honest)** | **20.19%** | **18.58%** | **−59.3%** | **−53.3%** |
| H3: as H2, delisted holdings worth zero | 19.43% | 17.80% | −59.3% | −53.3% |
| H4: as H2, unknown-sector stocks share one sector bucket | 20.81% | 21.50% | −55.2% | −52.2% |

The Midsmallcap 400 TRI made **14.18%** over the same window. Five random-pick runs on H2 made 5.1–10.0%, with a median of **8.44%**.

**What it says.**
1. **The strategy's edge is real (pass rule B: passed).**
   - On the honest universe it makes 20.19% after tax: **6 points a year over the index and 11.8 over random picks** with the same rules, costs and tax.
   - Survivorship bias was worth about 2–2.5 points (H1 → H2).
   - Delisting barely matters: only 1–2 holdings ever went dark while held. The rank and stop exits get out first. Even valuing them at zero (H3) costs 0.8 points.
2. **X3's advantage is smaller and less certain than it looked (pass rule A: FAILED).** X3 still makes more than the old rule in H2 and H3 (+1.6 points), but:
   - its worst fall is 6.0 points deeper (−59.3% against −53.3%), past the declared 5-point limit;
   - in H4 it makes *less* (20.81% against 21.50%).

   Both worst falls are the 2007–08 crash. That year X3 lost 45.6% against 37.6%, because a stop 10% below each Friday close still gave back more than selling everything on the first RED Friday. Under the declared rule, X3 is **flagged for the owner's review**. The live rule is unchanged until the owner decides.
3. **The 2008 drawdown is the real risk figure.** On the honest universe, about −53% to −59% is what this strategy can fall in a 2008-type crash, under either RED rule. The −40% to −45% quoted above came from the survivorship-biased data.
4. **Pending-action check (P2): kept.** Only part of check 6 can be tested: schemes, demergers and rights issues from NSE's list, treated as pending in the 45 or 90 days before the ex-date. It struck 13 and 29 buys, and the result moved by +0.04 points either way, with no change to the worst fall. Under the declared rule that's inconclusive or no harm, so the live check stays.
5. **Pledging check (P1): clearly hurts. Flagged for the owner's decision.**
   - **Data:** NSE shareholding-pattern filings for every week a stock made the buy shortlist. 1,317 filings across 560 stocks were collected and all parsed. Each filing counts only from its NSE broadcast time.
   - **Window:** July 2018 to July 2026. Filings in this format start in 2018.
   - **Result:** striking stocks whose promoters have pledged more than 20% of their holding cut CAGR from **27.68% to 22.31%** and made the worst fall *worse* (−30.2% against −22.1%). 72 distinct names were struck, which meets the declared bar of a CAGR drop of at least 1 point, no drawdown improvement and at least 20 strikes.
   - **Thresholds:** a 10% threshold hurt more. 50%, or 20% of total shares, were neutral on CAGR and still worsened the drawdown.
   - **The likely reason:** momentum stocks with 20–50% pledging went on to return 22.6% on average over the next 13 weeks, against 5.4% for unpledged names. They did better in 8 of 9 years, with no more big crashes.
   - **The limit:** the test cannot see 2008 or earlier, when pledge-driven collapses were worst.
   - **Decision (11 Dec 2026, Spec v2.7):** the owner retired the pledging strike. The figure is still shown in Step 4 as information. The owner also **kept X3**, accepting its deeper crash fall for the higher return.

Year by year, the honest run (H2) shows X3 ahead in 2007, 2009–2011, 2014, 2017, 2019 and 2021. The old rule is ahead in 2008, 2012, 2013, 2016, 2018, 2020 and 2023–2024; 2025 is a tie. Over 2007–2019, X3 made 12.7% against 10.7%. Over 2020–2025 it made 35.3% against 33.3%.

### Fundamentals tests (F0–F7, December 2026)

**Data.** NSE XBRL quarterly results for 645 of the 650 stocks, collected December 2026, give 16,750 clean quarters from mid-2018. They were built by `research/build_fundamentals.py` into `src/backend/app/data/backtest/fundamentals/quarters.csv`. The rules:
- **Point in time:** a quarter is usable only on a decision day strictly after its announcement date. That is enforced in `app/backtest/fundamentals_pit.py` and tested.
- The first-announced standalone filing is used. Missing announcement dates are treated as 90 days after quarter end.
- Shares = paid-up capital ÷ face value, so splits and bonuses are handled.
- **Balance-sheet items exist in the filings only from September 2022.**

**Design, declared first** in `research/trials_fund.json`:
- Choose window 2019-10 to 2022-12; check window 2023-01 to 2026-11. Both were already seen for the champion, so neither is a clean holdout.
- The base is the live champion. Unknown values pass.
- F8 rule: combine every filter that beats F0 by at least 1 point with a worst fall no more than 5 points deeper.

| Test | Buy only if… | CAGR, 2019–22 | Worst fall | Verdict |
|---|---|--:|--:|---|
| F0 | Champion as it is | **32.44%** | −17.4% | Baseline |
| F1 | Interest coverage ≥ 2 (the live veto's rule) | 26.61% | −13.6% | Rejected: −5.8 pts |
| F2 | Profitable over the trailing 4 quarters | 22.45% | −15.7% | Rejected: −10.0 pts |
| F3 | Latest-quarter profit up year on year | 31.14% | −23.6% | Rejected |
| F4 | Latest-quarter sales up ≥ 10% year on year | 25.46% | −17.6% | Rejected: −7.0 pts |
| F5 | ROE ≥ 15% | — | — | Not testable: no balance sheet before Sep 2022 |
| F6 | Debt / equity ≤ 1 | — | — | Not testable: same reason |
| F7 | P/E ≤ 60 | 32.66% | **−12.8%** | Closest, but short of the +1 point F8 bar |

No filter qualified for F8. At the user's request, F7 was then checked once on 2023–2026 as a **risk reducer**. It was chosen after seeing the choose window, so this is weak evidence either way. The pass rule was declared first: CAGR at most 1 point lower, and a worst fall at least 2 points shallower.

| 2023–2026 | CAGR | Worst fall | Longest underwater | Sharpe |
|---|--:|--:|--:|--:|
| F0 champion | 34.01% | **−18.9%** | 117 wk | 1.60 |
| F7: P/E ≤ 60 | **36.25%** | −19.5% | **94 wk** | **1.69** |

F7 **failed** the risk rule: its fall was 0.6 points deeper, though its return was 2.2 points higher. Across both windows it helps slightly, but on a different measure each time, and always inside the noise band.

**Verdict: no fundamental filter is adopted.**
- The quality filters (F1, F2 and F4) cost 6–10 points, almost all of it in 2020. The baseline made +84% that year against +60% for those three, because they blocked the loss-making and indebted turnarounds that led the post-COVID rally.
- Price momentum sees a turnaround before the quarterly results do.

**Gaps:**
- Banks' profit tags are not parsed yet, so banks pass untested.
- 15–25% of checks were unknown (stocks with fewer than 4 quarters of history), and those passed.
- No shareholding data was collected, so pledging and ownership tests were not possible.

The engine knob is `fundamental_filter={"min_coverage" | "min_ttm_pat" | "min_pat_yoy" | "min_rev_yoy" | "min_roe" | "max_de" | "max_pe": value}`.

### Multibaggers: what the system catches, and where research goes next

**The guiding idea: use fundamentals to find businesses that can grow 10×, and use momentum to decide when to own them and when to step aside.** This is how serious smallcap momentum traders work. The system already has the momentum half: the ranking, the regime filter and the exits. The fundamentals now being collected make the other half testable.

**How the champion treats big winners** (full-period backtest, 575 trades, 2006–2026):

| Fact | Number |
|---|---|
| Trades that doubled / tripled / reached 5× | 17 / 2 / 0 |
| Best trades | TITAGARH 3.2×, DIXON 3.1×, BALRAMCHIN 2.9×, JAIBALAJI 2.9× |
| Share of net profit from the top 2% of trades (11) | **78%** (the top 5% made 123%) |
| How the 17 doublers ended | 10 by regime RED, 7 by rank exit, **0 by the 20% stop** |

- From 2020 to Jul 2026, **241** universe stocks rose 10× or more from low to high. The system traded **160** of them, and the most it made from any single stock was **3.8×** (CUPID).
- It catches **slices** of a multibagger, not the whole run, for four reasons:
  - It buys only after months of proven strength.
  - Regime RED sells everything, and the stock is bought back higher later.
  - The formula divides by volatility, so the wildest movers drop in rank between legs.
  - Positions stay at a fixed 10% and are never added to.
- These counts are flattered by survivorship bias: many stocks are in today's index *because* they rose 10×.

**What the research says multibaggers share** (Bessembinder; Motilal Oswal Wealth Creation Studies; Mayer, *100 Baggers*):
- small starting size;
- high ROE/ROCE and low debt;
- profits growing 20%+ a year for years, reinvested at high returns;
- a reasonable starting price;
- owner-operators with clean governance.

About 4% of stocks create all the market's net wealth. Behaviour matters as much as method: the big winners only pay if you hold them through deep dips.

**Next research steps.** Each will be declared before it runs and logged like Tests 1–7. Because the holdout is spent, any winner must be forward-walked on paper before going live.

| Step | Idea | Needs |
|---|---|---|
| 1 | **Let winners run:** positions up ≥ 100% get a wide trailing stop instead of the regime and rank exits (10 of 17 doublers were cut by regime RED) | Price data (ready) |
| 2 | **Earnings-growth filter:** buy only momentum stocks with strong profit growth, the multibagger engine | Fundamentals store |
| 3 | **Quality filter:** ROE, debt and margins, to skip junk rallies | Fundamentals store |
| 4 | **Live fundamental veto tested:** interest coverage and pledging, which the backtest has never been able to check | Fundamentals store |
| 5 | **Pyramiding:** add to winners that keep ranking at the top | Price data |

### Fundamentals data store (collected December 2026)

There is free, point-in-time quarterly-results data in NSE's filings. NSE serves it only to a real browser, so it is collected in the user's own Chrome, slowly, by [research/nse_collector.js](research/nse_collector.js).

**Phase 1: filing lists.** For each stock, the collector reads NSE's legacy results feed (up to Dec 2024) and the Integrated Filing feed (Mar 2025 onwards). Each filing gives:
- the quarter and the **exact announcement date and time**;
- standalone or consolidated, and original or revised;
- the link to its XBRL file.

**Phase 2: result files.** For each quarter, the collector reads the first-announced standalone filing, or the consolidated one if no standalone exists. It saves, in batches:
- the extracted numbers: sales, other income, finance costs, depreciation, PBT, net profit, EPS, and the half-yearly equity, borrowings and assets;
- the **complete original XBRL text**, gzipped, so any future field can be rebuilt without going back to NSE.

**Missing files.** A file NSE no longer has (HTTP 404) is recorded as missing and skipped. Any other refusal stops the run, which then resumes from the last saved batch.

**Coverage.** The machine-readable files run from mid-2018 to the latest quarter. Earlier years exist only as HTML pages.
- First pass: the **416 stocks the champion shortlisted (ranks 1–15) from 2018 to 2026**, listed in `research/shortlist_2018_2026.json` (built by `research/shortlist_symbols.py`).
- Second pass: the remaining universe stocks.

**Where the files live:** `src/backend/app/data/backtest/fundamentals/raw/`
- `nse_index_*.json` are the filing lists.
- `nse_<tag>_bNN*.json.gz` are the per-batch numbers plus full XBRL.

**Using the data in backtests.**
- A quarter becomes visible **only after its announcement date**, never at quarter-end.
- **EPS is not split-adjusted**, so growth is measured on net profit.
- Some quarters have only consolidated results, and the series flags the switch.

> **Back up `fundamentals/raw/`** off this PC, for example to a USB drive or cloud storage. The raw XBRL bundles are too large for git, so that copy is the only spare.

---

## Running it

Windows PowerShell (`&&` is not supported; run these separately):

```powershell
# backend — http://127.0.0.1:8000, docs at /docs
cd src/backend
py -3.14 -m uvicorn app.main:app --reload

# frontend — http://localhost:5173, proxies /api to :8000
cd src/frontend
npm install
npm run dev
```

Use `py -3.14`, not `python`: on this machine `python` resolves to an older
install without the project's packages.

Tests and the type-generation step:

```powershell
cd src/backend
py -3.14 -m pytest -q                              # ~1,000 tests, ~9 minutes
py -3.14 -m pytest -q --cov=app --cov-report=term-missing   # backend 100% (19 Dec 2026; not enforced)
py -3.14 -m pytest -q -rx                          # also lists any recorded caveats (none today)
py -3.14 scripts/export_openapi.py                 # dump the OpenAPI schema

cd src/frontend
npm run gen:api                     # regenerate TS types from the backend OpenAPI
npm test                            # ~70 tests (vitest)
npm run test:coverage               # ENFORCED: the files listed in vite.config.ts must stay at 100%
npm run build
```

Coverage is a measurement, not the goal. Backend coverage reached 100% on 19 Dec 2026 (1,053
tests). It is not enforced in CI, so re-check it after changes. Every test asserts behaviour, and
lines that could never run were deleted rather than tested. Closing the last gaps found a real bug
(the Renko research exit never replayed its history; fixed). Add tests where behaviour matters,
never just to execute a line. The frontend gate in `vite.config.ts` is enforced, but it covers
only the files listed there (about 29% of frontend code overall), so run `npm run test:coverage`
before committing changes to those files.

Python 3.14, deps in [requirements.txt](requirements.txt).

**Caveats are recorded as tests.** When a test exposes behaviour the Rulebook
would not accept, it is marked `xfail(strict=True)` with the reason, asserting
what the code *should* do; `-rx` lists them, and the suite goes red if one is
fixed without its marker being removed. The 21 recorded on 14 November 2026
were all fixed the next day (Spec v2.4) and are now ordinary regression tests,
each carrying a comment describing the defect it guards against. A few
behaviours are deliberately left as they are and *pinned* by tests named
`test_caveat_...` — for example, the fast sweep fills stops at the week's low
and cannot separate formulas less than about two points apart.

**After changing prices or a universe**, the next formula sweep rebuilds its
feature panel (about half an hour for 400 names): cached panels now carry a
fingerprint of the files they were built from, and panels cached before
15 November 2026 have none, so each is rebuilt once.

## Layout

```
src/
  backend/                  FastAPI — the only backend
    app/
      routers/              thin: parse request -> call service -> return
      services/             orchestration: load cycle, guard the gate, save
      repositories/         the only layer that touches disk
      domain/               pure math — no I/O
        strategy/           THE RULES, shared by the live app and the backtest
        supertrend.py, indicators.py, scoring_formula.py, momentum_score.py
      integrations/         read-only market/NSE data (yfinance, constituents,
                            ASM/GSM surveillance, fundamentals)
      schemas/              Pydantic — the source of truth for the OpenAPI
      backtest/             research engine: price store, universes, portfolio,
                            costs, tax, benchmarks, metrics, weekly loop, runs
      data/                 runtime state (see below)
    tests/                  unit + integration
  frontend/                 React 18 + Vite + TypeScript
    src/features/           one folder per tab/step panel
    src/components/         AccordionStep, Tabs, MultiSelect, LineChart
  shared/                   openapi.json + generated TS types
```

### Data

One JSON file per weekly cycle — git-diffable, no database.

| Path (under `src/backend/app/data/`) | What | Versioned |
|------|------|-----------|
| `holdings_ledger.csv` | your live positions | yes |
| `journal.jsonl` / `.md` | the permanent weekly record | yes |
| `cycles/` + `_current_cycle.json` | working cycle state | no |
| `prices/`, `backtest/prices/` | downloaded OHLCV caches (~300 MB) | no |
| `backtest/runs/` | run config + headline metrics (the research log) | yes |
| `backtest/universes/` | universe snapshots (needed to reproduce results) | yes |
| `backtest/benchmarks/` | downloaded total-return index history (manual) | yes |
| `backtest/results/` | full curves, weeks, trades (~500 KB each) | no |

> **Before pushing this repo anywhere public**, uncomment the ledger and journal
> lines in [.gitignore](.gitignore) — they contain real positions, quantities and
> entry prices, and removing them after a push does not remove them from history.

### Design decisions worth knowing

- **One active cycle at a time.** Starting a second returns 409.
- **Preview then commit.** `run` computes; `advance` writes the ledger/journal.
  Re-opening a step invalidates everything downstream.
- **Close vs Delete a cycle.** *Close* keeps it as history and keeps its journal
  row; *Delete* removes both — a discarded test run leaves no trace. Neither
  reverts ledger changes already committed, because the app cannot know whether
  you have already acted on them.
- **Momentum lookbacks are fixed trading-candle counts**, `months × 21`
  (6M = 126), never calendar dates.
- **Price staleness is judged by the cache's last bar date**, never file
  mtime — a stale price is a wrong decision, not just a wrong display.

## Future plan

Model work (learned ranking, regime or execution models) happens in a private
copy of this repo, not here, so the live trading code stays untouched.

1. **Copy, don't fork.** GitHub won't fork your own repo into the same
   account. Create an empty **private** repo (e.g. `jerald-momentum-ml`), then:
   ```powershell
   git clone https://github.com/jeraldpraveen/jerald-momentum-bot jerald-momentum-ml
   cd jerald-momentum-ml
   git remote rename origin upstream
   git remote add origin https://github.com/jeraldpraveen/jerald-momentum-ml
   git push -u origin main
   ```
   `git pull upstream main` brings rule fixes across. Never push to `upstream`.
2. **Real positions come along.** The ledger and journal are in git history, so
   the copy has them too. Keep it private; if it may ever go public, start with
   fresh history instead of cloning.
3. **Price caches aren't in git.** Copy `app/data/prices/` and
   `app/data/backtest/prices/` (~300 MB) across by hand to avoid re-downloading.
4. **Leave the shared rules alone in the copy.** Put model code in new folders
   (`app/ml/`, `app/data/ml/`) and don't edit `app/domain/strategy/`, so pulls
   from upstream stay conflict-free and models are tested against the rules
   you actually trade.
5. **Bringing a winner back.** Only after a model passes walk-forward testing
   and the shadow period: bring over just the frozen trained model and its
   scoring function as one change. Don't merge the experiment code.
