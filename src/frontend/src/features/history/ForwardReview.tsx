import { useEffect, useState } from "react";
import { api, ApiRequestError } from "../../api/client";
import type { ForwardReview as Review } from "../../api/types";

const pct = (v: number | null | undefined) => (v == null ? "—" : `${v.toFixed(2)}%`);
const rs = (v: number | null | undefined) =>
  v == null ? "—" : `${v < 0 ? "−" : ""}₹${Math.abs(Math.round(v)).toLocaleString("en-IN")}`;
const diff = (v: number | null | undefined, p: number | null | undefined) =>
  v == null ? "—" : `${rs(v)} (${pct(p)})`;

// Forward review (19 Dec 2026) — evidence from live weeks, never from backtests.
// 1) Each live X3 RED spell against what exit-all would have done.
// 2) Live fill slippage against the backtest's assumption.
export function ForwardReview() {
  const [data, setData] = useState<Review | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.getForwardReview()
      .then(setData)
      .catch((e) => setError(e instanceof ApiRequestError ? e.message : String(e)));
  }, []);

  if (error) return <p className="error-box">Forward review: {error}</p>;
  if (!data) return <p className="muted">Loading forward review…</p>;
  const f = data.fills;

  return (
    <div className="scan-results">
      <h4 className="jr-head">Forward review — live evidence</h4>

      <h4>X3 vs exit-all, per RED spell — provisional, not decision-grade</h4>
      <p className="muted">
        Gross = market value at the two realisations. Net ≈ both sides as cash at the spell end,
        with sale costs and after-tax parking yield; capital-gains tax and re-entry timing are
        left out. Use it to observe behaviour, not to say what X3 cost or saved.
      </p>
      {data.red_spells.length === 0 ? (
        <p className="muted">No X3 RED spell in the journal yet. The first RED week starts the record.</p>
      ) : (
        <div className="scan-table-wrap">
          <table className="scan-table">
            <thead>
              <tr>
                <th>Spell</th><th className="num">RED weeks</th><th>Status</th>
                <th className="num">Exit-all (gross)</th><th className="num">X3 (gross)</th>
                <th className="num">X3 − exit-all, gross</th>
                <th className="num">X3 − exit-all, net ≈</th>
              </tr>
            </thead>
            <tbody>
              {data.red_spells.map((s) => (
                <tr key={s.start}>
                  <td>{s.start} → {s.end ?? "ongoing"}</td>
                  <td className="num">{s.red_weeks}</td>
                  <td title={s.problem || undefined}>
                    {s.status}{s.complete ? "" : " (incomplete)"}
                  </td>
                  <td className="num">{rs(s.exit_all_value)}</td>
                  <td className="num">{rs(s.x3_value)}</td>
                  <td className="num">{diff(s.x3_minus_exit_all, s.x3_minus_exit_all_pct)}</td>
                  <td className="num">{diff(s.net_difference, s.net_difference_pct)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h4>Veto record — what struck names did next</h4>
      {!data.vetoes || data.vetoes.groups.length === 0 ? (
        <p className="muted">No strike-outs in the journal yet.</p>
      ) : (
        <>
          <p className="muted">
            {data.vetoes.cases.length} veto case(s). Each struck name is compared with that
            week&apos;s selected buys (the Friday list, not necessarily filled), both bought at
            Monday&apos;s open and cut at −20%. A stock is measured only on its own prices. A row
            means nothing until it has {data.vetoes.min_cases} cases matured at 13 weeks; vetoes
            stay frozen until then.
          </p>
          <div className="scan-table-wrap">
            <table className="scan-table">
              <thead>
                <tr>
                  <th>Veto</th><th className="num">Cases</th>
                  <th className="num">Matured 4w / 13w</th>
                  <th className="num">Struck, 13w</th><th className="num">Selected, 13w</th>
                  <th className="num">Struck, 4w</th><th className="num">Selected, 4w</th>
                  <th className="num">Veto helped</th>
                </tr>
              </thead>
              <tbody>
                {data.vetoes.groups.map((g) => (
                  <tr key={g.key} className={g.readable ? "" : "row-ineligible"}>
                    <td>{g.key}</td>
                    <td className="num">{g.cases}</td>
                    <td className="num">{g.matured_4w} / {g.matured_13w}</td>
                    <td className="num">{pct(g.mean_ret_13w)}</td>
                    <td className="num">{pct(g.mean_buys_ret_13w)}</td>
                    <td className="num">{pct(g.mean_ret_4w)}</td>
                    <td className="num">{pct(g.mean_buys_ret_4w)}</td>
                    <td className="num">
                      {g.helped_share == null ? "—" : `${Math.round(g.helped_share * 100)}%`}
                      {g.readable ? "" : " (too few)"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {data.vetoes.cases.some((c) => c.note) && (
            <>
              <h4>Not measured or incomplete</h4>
              <ul className="actions">
                {data.vetoes.cases.filter((c) => c.note).map((c) => (
                  <li key={`${c.date}-${c.symbol}`}>
                    {c.date} {c.symbol} ({c.step}): {c.note}
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}

      <h4>Fill quality — directional (your ledger vs a Yahoo reference)</h4>
      <p>
        Buys: {f.buys}, average {pct(f.mean_buy_slippage_pct)} versus the Yahoo reference open ·
        Sells: {f.sells}, average {pct(f.mean_sell_slippage_pct)} adverse ·
        backtest assumes {pct(f.backtest_slippage_pct)} each way
        {f.unmeasured > 0 && <> · {f.unmeasured} fill(s) could not be measured</>}
      </p>
      {!f.enough_to_calibrate && (
        <p className="muted">
          {f.buys + f.sells} fills so far — too few to change the backtest&apos;s assumption
          (need at least {f.min_for_calibration ?? 30}, and NSE reference prices).
        </p>
      )}
    </div>
  );
}
