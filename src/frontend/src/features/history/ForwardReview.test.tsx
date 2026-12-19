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
});
