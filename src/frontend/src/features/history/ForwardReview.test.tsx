import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ getForwardReview: vi.fn() }));
vi.mock("../../api/client", () => ({ api, ApiRequestError: class extends Error {} }));

import { ForwardReview } from "./ForwardReview";

const FILLS = { rows: [], buys: 12, sells: 1, mean_buy_slippage_pct: 0.38,
                mean_sell_slippage_pct: 1.7, unmeasured: 0, backtest_slippage_pct: 0.25 };

beforeEach(() => vi.clearAllMocks());

describe("ForwardReview", () => {
  it("says the RED record has not started, and shows fill slippage against the backtest", async () => {
    api.getForwardReview.mockResolvedValue({ red_spells: [], fills: FILLS });
    render(<ForwardReview />);
    expect(await screen.findByText(/No X3 RED spell in the journal yet/)).toBeTruthy();
    expect(screen.getByText(/Buys: 12, average 0.38% versus the Yahoo reference open/).textContent)
      .toContain("backtest assumes 0.25% each way");
    expect(screen.getByText(/13 fills so far — too few/)).toBeTruthy();
  });

  it("lists each RED spell with X3 minus exit-all", async () => {
    api.getForwardReview.mockResolvedValue({
      fills: FILLS,
      red_spells: [{ start: "2026-10-02", end: "2026-10-16", red_weeks: 2, status: "closed",
                     complete: true, holdings: [], exit_all_value: 1980, x3_value: 1900,
                     x3_minus_exit_all: -80, x3_minus_exit_all_pct: -4.04,
                     net_difference: -95, net_difference_pct: -4.8 }],
    });
    render(<ForwardReview />);
    expect(await screen.findByText("2026-10-02 → 2026-10-16")).toBeTruthy();
    expect(screen.getByText("−₹80 (-4.04%)")).toBeTruthy();
    expect(screen.getByText("−₹95 (-4.80%)")).toBeTruthy();
    expect(screen.getByText(/provisional, not decision-grade/)).toBeTruthy();
  });

  it("shows the veto record, flagged as too few until it has enough matured cases", async () => {
    api.getForwardReview.mockResolvedValue({
      red_spells: [], fills: FILLS,
      vetoes: {
        cases: [{ date: "2026-11-27", symbol: "CUPID", rank: 2, step: "fundamental",
                  rules: ["NSE surveillance (ASM/GSM)"] },
                { date: "2026-11-27", symbol: "HALTCO", rank: 5, step: "fundamental",
                  rules: ["NSE surveillance (ASM/GSM)"],
                  note: "no price after 2026-12-04 — stopped trading or not covered; not measured" }],
        groups: [{ key: "rule: NSE surveillance (ASM/GSM)", cases: 6, matured_4w: 2,
                   matured_13w: 0, mean_ret_4w: 12.5, mean_buys_ret_4w: 3.1,
                   mean_ret_13w: null, mean_buys_ret_13w: null, helped_share: 0.5,
                   readable: false }],
        min_cases: 30, basis: "",
      },
    });
    render(<ForwardReview />);
    expect(await screen.findByText("rule: NSE surveillance (ASM/GSM)")).toBeTruthy();
    expect(screen.getByText("50% (too few)")).toBeTruthy();
    expect(screen.getByText("12.50%")).toBeTruthy();
    expect(screen.getByText(/2 veto case\(s\)/)).toBeTruthy();
    expect(screen.getByText("Not measured or incomplete")).toBeTruthy();
    expect(screen.getByText(/2026-11-27 HALTCO \(fundamental\): no price after 2026-12-04/))
      .toBeTruthy();
    expect(screen.queryByText(/CUPID \(fundamental\):/)).toBeNull();
  });

  it("says when there are no strike-outs yet", async () => {
    api.getForwardReview.mockResolvedValue({ red_spells: [], fills: FILLS,
      vetoes: { cases: [], groups: [], min_cases: 30, basis: "" } });
    render(<ForwardReview />);
    expect(await screen.findByText("No strike-outs in the journal yet.")).toBeTruthy();
  });
});
