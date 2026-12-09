"""25-year projection of the X3 strategy from its own backtest weeks.

Usage: py -3.14 research/x3_projection.py <curves_dir> <out.html>

<curves_dir> holds x3.json and champion.json (weekly equity curves from full
2006-2026 backtest runs). Method: block bootstrap of real weekly returns
(26-week blocks, so crashes and rebounds stay in sequence), 10,000 paths of
25 years, no leverage: Rs 1 lakh to start, Rs 1 lakh added at the start of
every later month, all profits reinvested. Two scenarios: the backtest's own
weeks, and a conservative one with 5 points a year taken off every path for
survivorship bias and a less generous future.
"""
import base64
import io
import json
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

CURVES, OUT = sys.argv[1], sys.argv[2]
START = 100_000.0            # Rs 1 lakh to start
MONTHLY = 100_000.0          # Rs 1 lakh added at the start of every later month
YEARS, WPY, PATHS, BLOCK = 25, 52, 10_000, 26
HAIRCUT = 0.05               # conservative scenario: 5 points a year less
INFL = 0.05                  # inflation assumption for "today's rupees"
SEED = 20261208


def load(name):
    d = json.load(open(f"{CURVES}/{name}.json"))
    eq = np.array([v for _, v in d["curve"]], dtype=float)
    return d, eq[1:] / eq[:-1] - 1


def simulate(rets, haircut=0.0):
    rng = np.random.default_rng(SEED)
    n, weeks = len(rets), YEARS * WPY
    growth = np.log1p(rets) + np.log1p(-haircut) / WPY
    out = np.empty((PATHS, weeks))
    for p in range(PATHS):
        idx = []
        while len(idx) < weeks:
            s = rng.integers(0, n - BLOCK)
            idx.extend(range(s, s + BLOCK))
        out[p] = growth[idx[:weeks]]
    unit = np.exp(np.cumsum(out, axis=1))                   # growth of Re 1, no additions
    g = np.exp(out)
    eq = np.empty_like(out)
    bal = np.full(PATHS, START)
    for w in range(weeks):
        if w and CONTRIB[w]:
            bal = bal + MONTHLY
        bal = bal * g[:, w]
        eq[:, w] = bal
    return eq, unit


def stats(sim):
    eq, unit = sim
    yearly = eq[:, WPY - 1::WPY]                            # rupee balance at each year end
    peak = np.maximum.accumulate(unit, axis=1)              # falls of the STRATEGY itself:
    dd = (unit / peak - 1).min(axis=1)                      # additions would hide them
    return yearly, dd


# month starts on the weekly grid: week w opens a new month when floor(w*12/52) steps up
CONTRIB = np.zeros(YEARS * WPY, dtype=bool)
for w in range(1, YEARS * WPY):
    CONTRIB[w] = (w * 12) // WPY != ((w - 1) * 12) // WPY


def invested(year):
    """Rupees put in by the end of `year` (1 initial + monthly additions)."""
    return START + MONTHLY * int(CONTRIB[:year * WPY].sum())


def irr(final, year):
    """Money-weighted annual return: the rate at which the deposits grow to `final`."""
    flows = [(0, START)] + [(w, MONTHLY) for w in range(year * WPY) if CONTRIB[w]]
    lo, hi = -0.99, 2.0
    for _ in range(80):
        mid = (lo + hi) / 2
        fv = sum(a * (1 + mid) ** ((year * WPY - w) / WPY) for w, a in flows)
        lo, hi = (mid, hi) if fv < final else (lo, mid)
    return (lo + hi) / 2


def lakh(x):
    v = x / 1e5
    return f"₹{v/100:,.2f} Cr" if v >= 100 else f"₹{v:,.1f} L"


def pct(x):
    return f"{x*100:.1f}%"


def fan_png(sets):
    fig, ax = plt.subplots(figsize=(10, 4.2), dpi=150)
    yrs = np.arange(0, YEARS + 1)
    for label, yearly, colour in sets:
        q = np.vstack([np.full(3, START), np.percentile(yearly, [10, 50, 90], axis=0).T])
        ax.fill_between(yrs, q[:, 0], q[:, 2], color=colour, alpha=0.15)
        ax.plot(yrs, q[:, 1], color=colour, lw=2, label=f"{label}: median (band = P10–P90)")
    ax.plot(yrs, [START] + [invested(y) for y in range(1, YEARS + 1)], color="#555",
            lw=1.5, ls="--", label="Money you put in")
    ax.set_yscale("log")
    ax.set_xlabel("Years")
    ax.set_ylabel("Portfolio value (₹, log scale)")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: lakh(v)))
    ax.grid(alpha=0.3)
    ax.legend(loc="upper left", fontsize=9)
    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png")
    return base64.b64encode(buf.getvalue()).decode()


def schedule_rows(yearly):
    rows = []
    for y in range(YEARS):
        col = yearly[:, y]
        p10, p50, p90 = np.percentile(col, [10, 50, 90])
        inv = invested(y + 1)
        real = p50 / (1 + INFL) ** (y + 1)
        below = (col < inv).mean()
        hl = ' class="hl"' if (y + 1) % 5 == 0 else ""
        rows.append(f"<tr{hl}><td>{y+1}</td><td>{lakh(inv)}</td><td>{lakh(p10)}</td>"
                    f"<td><b>{lakh(p50)}</b></td><td>{lakh(p90)}</td><td>{lakh(p50 - inv)}</td>"
                    f"<td>{lakh(real)}</td><td>{pct(irr(p50, y + 1))}</td>"
                    f"<td>{pct(below)}</td></tr>")
    return "\n".join(rows)


def year_returns(d):
    eq = {}
    for date, v in d["curve"]:
        eq[date[:4]] = v
    ks = sorted(eq)
    return {b: eq[b] / eq[a] - 1 for a, b in zip(ks, ks[1:])}


def main():
    x3, r = load("x3")
    ch, _ = load("champion")
    base_paths = simulate(r)
    cons_paths = simulate(r, HAIRCUT)
    base_y, base_dd = stats(base_paths)
    cons_y, cons_dd = stats(cons_paths)
    png = fan_png([("Backtest weeks", base_y, "#1f4e9c"),
                   ("Conservative (−5 pts/yr)", cons_y, "#c0632b")])

    def headline(yearly, dd):
        fin = yearly[:, -1]
        p10, p50, p90 = np.percentile(fin, [10, 50, 90])
        return {
            "p10": lakh(p10), "p50": lakh(p50), "p90": lakh(p90),
            "cagr50": pct(irr(p50, YEARS)), "cagr10": pct(irr(p10, YEARS)),
            "dd40": pct((dd <= -0.40).mean()), "dd50": pct((dd <= -0.50).mean()),
            "dd60": pct((dd <= -0.60).mean()), "ddmed": pct(np.median(dd)),
            "loss5": pct((yearly[:, 4] < invested(5)).mean()),
            "loss10": pct((yearly[:, 9] < invested(10)).mean()),
            "lossend": pct((fin < invested(YEARS)).mean()),
        }
    hb, hc = headline(base_y, base_dd), headline(cons_y, cons_dd)

    m, t = x3["metrics"], x3["tax"] or {}
    yr_x3, yr_ch = year_returns(x3), year_returns(ch)
    hist = "".join(
        f"<tr><td>{y}</td><td class='{'neg' if yr_x3[y] < 0 else 'pos'}'>{pct(yr_x3[y])}</td>"
        f"<td class='{'neg' if yr_ch[y] < 0 else 'pos'}'>{pct(yr_ch[y])}</td></tr>"
        for y in sorted(yr_x3))

    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>X3 Strategy — 25-Year Projection from Backtest</title>
<style>
@page {{ size: A4 landscape; margin: 12mm; }}
body {{ font-family: Segoe UI, Arial, sans-serif; color:#1d2433; font-size:10.5px; }}
h1 {{ color:#1f3a7a; font-size:22px; margin:0; }}
.sub {{ color:#555; margin:2px 0 8px; font-size:11.5px; }}
h2 {{ color:#1f3a7a; font-size:13px; border-bottom:2px solid #1f3a7a; padding-bottom:2px; margin:12px 0 6px; }}
table {{ border-collapse:collapse; width:100%; }}
th {{ background:#1f3a7a; color:#fff; padding:4px 6px; text-align:right; font-weight:600; }}
th:first-child, td:first-child {{ text-align:left; }}
td {{ padding:3px 6px; border-bottom:1px solid #e3e7ef; text-align:right; }}
tr.hl td {{ background:#eef2fa; font-weight:600; }}
.grid {{ display:grid; grid-template-columns: 1fr 1fr 1fr; gap:10px; }}
.box {{ border:1px solid #d5dbe8; padding:6px 8px; }}
.box b.big {{ font-size:16px; color:#1f3a7a; }}
.two {{ display:grid; grid-template-columns: 1.2fr 1fr; gap:14px; }}
.pos {{ color:#17803d; }} .neg {{ color:#b42318; }}
.note {{ background:#f5f7fb; border-left:4px solid #1f3a7a; padding:6px 10px; margin-top:8px; }}
.warn {{ background:#fff6ed; border-left:4px solid #c0632b; padding:6px 10px; margin-top:8px; }}
.pb {{ page-break-before: always; }}
</style></head><body>

<h1>X3 Strategy — 25-Year Projection</h1>
<div class="sub">Monte Carlo of 10,000 paths built from the strategy's own backtest weeks (2006–2026) •
₹1 lakh to start + ₹1 lakh every month • All profits reinvested • No leverage • After costs and tax on every sale</div>

<h2>Model inputs</h2>
<div class="grid">
<div class="box"><b>Your plan</b><br><b class="big">₹1 L + ₹1 L / month</b><br>₹1 lakh to start, ₹1 lakh added at the start of
every later month (₹12 L a year; {lakh(invested(YEARS))} over {YEARS} years). Every rupee of profit stays invested. No borrowing.</div>
<div class="box"><b>Return source</b><br><b class="big">Real weekly returns</b><br>{len(r):,} weeks of X3 backtest,
2006–2026, re-sampled in 26-week blocks so crashes and recoveries stay in order.</div>
<div class="box"><b>Backtest it comes from</b><br><b class="big">{m['cagr_pct']:.2f}% CAGR</b><br>Worst fall {m['max_drawdown_pct']:.1f}%;
after exit tax {t.get('cagr_after_exit_pct', 0):.2f}%. Champion (live) 18.66% after tax; index 14.79%.</div>
</div>

<h2>Headline: where your money could be after 25 years (you put in {lakh(invested(YEARS))})</h2>
<table>
<tr><th>Scenario</th><th>Bad case (P10)</th><th>Median</th><th>Good case (P90)</th><th>Your return, median*</th><th>Your return, bad case*</th>
<th>Chance strategy falls ≥40%</th><th>≥50%</th><th>Worth less than you put in: after 5 yrs</th><th>after 10 yrs</th></tr>
<tr><td><b>Backtest weeks</b></td><td>{hb['p10']}</td><td><b>{hb['p50']}</b></td><td>{hb['p90']}</td><td>{hb['cagr50']}</td><td>{hb['cagr10']}</td>
<td>{hb['dd40']}</td><td>{hb['dd50']}</td><td>{hb['loss5']}</td><td>{hb['loss10']}</td></tr>
<tr><td><b>Conservative (−5 pts/yr)</b></td><td>{hc['p10']}</td><td><b>{hc['p50']}</b></td><td>{hc['p90']}</td><td>{hc['cagr50']}</td><td>{hc['cagr10']}</td>
<td>{hc['dd40']}</td><td>{hc['dd50']}</td><td>{hc['loss5']}</td><td>{hc['loss10']}</td></tr>
</table>
<img src="data:image/png;base64,{png}" style="width:100%; margin-top:6px;">
<div class="warn"><b>Read this first.</b> The "Backtest weeks" scenario assumes the future looks like 2006–2026. The backtest
is flattered by survivorship bias (today's index members applied to all history) and 2020–2026 was an unusually strong
period for Indian small caps. Treat the <b>conservative</b> line as the more realistic planning case.
*"Your return" is money-weighted (like XIRR): the yearly rate at which your monthly deposits grow to that value.
Falls are measured on the strategy itself; your monthly additions would make a fall look smaller in rupees than it is. Half of all paths
end below the median. Falls of 40% or more are <b>expected</b>, not unlikely.</div>

<h2 class="pb">Year-by-year schedule — Backtest weeks scenario</h2>
<table>
<tr><th>Year</th><th>You put in</th><th>Bad case (P10)</th><th>Median</th><th>Good case (P90)</th><th>Median profit</th>
<th>Median in today's ₹ ({INFL*100:.0f}% infl.)</th><th>Your return so far*</th><th>Chance worth less than put in</th></tr>
{schedule_rows(base_y)}
</table>

<h2 class="pb">Year-by-year schedule — Conservative scenario (−5 points a year)</h2>
<table>
<tr><th>Year</th><th>You put in</th><th>Bad case (P10)</th><th>Median</th><th>Good case (P90)</th><th>Median profit</th>
<th>Median in today's ₹ ({INFL*100:.0f}% infl.)</th><th>Your return so far*</th><th>Chance worth less than put in</th></tr>
{schedule_rows(cons_y)}
</table>

<h2 class="pb">Where the numbers come from</h2>
<div class="two">
<div>
<table><tr><th>Year</th><th>X3 (backtest)</th><th>Champion (live rules)</th></tr>{hist}</table>
<div class="note">Calendar-year returns from year-end Friday equity, after costs and tax paid on each sale.
2007 is measured from late July 2006; 2026 runs to 13 November.</div>
</div>
<div>
<div class="note"><b>The X3 rules.</b> Weekly momentum ranking of NIFTY Midsmallcap 400 + Microcap 250 stocks;
buy ranks 1–15 that pass the technical and fundamental veto; ~10% per stock, max 3 per sector and 4 microcaps;
20% stop-loss; sell when a holding ranks worse than 50. Market regime: Supertrend (1, 2.5) on NIFTY 500 weekly.
<b>On a RED week, X3 sells nothing for the regime and buys nothing; it raises every stop to 10% below that
Friday's close</b> (stops never lowered).</div>
<div class="note"><b>Method.</b> {PATHS:,} paths × {YEARS} years. Each path strings together random 26-week stretches of the
real X3 backtest, so a path can contain 2008-style crashes, sideways years and 2020-style booms in any order.
Percentiles (P10 / median / P90) are taken across paths each year. "Chance of a ≥40% fall" is the share of paths that,
at some point, fell 40% or more from a previous peak. Conservative scenario: every week's growth reduced by the equivalent of
5 percentage points a year. Deposits: ₹1 lakh at the start, then ₹1 lakh at each month start (52-week years); every
deposit is invested at once on the strategy's terms and all profit stays invested.</div>
<div class="warn"><b>Risk disclosure.</b> This is a statistical projection of a backtest, not a forecast or a promise.
Backtests overstate live results (survivorship bias, perfect execution, no behavioural mistakes). Block bootstrapping
cannot invent crises worse than those already in 2006–2026. X3 is a <b>research candidate, not yet adopted</b>; the live
strategy is the champion, which sells everything on RED. Using borrowed money would multiply every fall shown here and can
wipe out the account. This is not investment advice.</div>
</div></div>
</body></html>"""
    open(OUT, "w", encoding="utf-8").write(html)
    print("written", OUT, hb, hc)


if __name__ == "__main__":
    main()
