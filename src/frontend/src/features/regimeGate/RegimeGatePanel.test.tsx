import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Cycle } from "../../api/types";

const api = vi.hoisted(() => ({
  getRegimeOptions: vi.fn(),
  runPartA: vi.fn(),
  advancePartA: vi.fn(),
}));

vi.mock("../../api/client", () => {
  class ApiRequestError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.status = status;
    }
  }
  return { api, ApiRequestError };
});

vi.mock("../../components/ReopenStepButton", () => ({
  ReopenStepButton: ({ stepId }: { stepId: string }) => <span>reopen:{stepId}</span>,
}));

import { RegimeGatePanel } from "./RegimeGatePanel";

const OPTIONS = {
  indices: [
    { id: "nifty500", label: "NIFTY 500", ticker: "^CRSLDX", kind: "index", note: "" },
    { id: "nifty50", label: "NIFTY 50", ticker: "^NSEI", kind: "index", note: "" },
  ],
  filters: [
    { id: "st_1_2_5", label: "Supertrend (1, 2.5)" },
    { id: "always_green", label: "Always GREEN (no filter)" },
  ],
  default_index_id: "nifty500",
  default_filter_id: "st_1_2_5",
};

function output(over: Record<string, unknown> = {}) {
  return {
    regime: "GREEN", week_end: "2026-07-17", index_close: 200, line_label: "Supertrend",
    line_value: 190, index_id: "nifty500", index_label: "NIFTY 500", index_ticker: "^CRSLDX",
    filter_id: "st_1_2_5", filter_label: "Supertrend (1, 2.5)", indicator: "supertrend",
    data_source: "test", ratified_index: true, ratified_filter: true, week_matches_cycle: true,
    previous_regime: null, reentry_required: false, actions: [], active_holdings: [],
    pending_exit: [], red_action: "exit_all", stop_raises: [], ...over,
  };
}

function cycle(out: Record<string, unknown> | null, input: Record<string, unknown> | null = null): Cycle {
  return {
    cycle_id: "2026-07-17",
    current_step: "part_a_regime_gate",
    steps: { part_a_regime_gate: { status: out ? "done" : "pending", output: out, input,
                                   error: null } },
  } as unknown as Cycle;
}

const indexSelect = () => screen.getAllByRole("combobox")[0] as HTMLSelectElement;
const filterSelect = () => screen.getAllByRole("combobox")[1] as HTMLSelectElement;

const setup = (c: Cycle) => render(<RegimeGatePanel cycle={c} onCycleChange={vi.fn()} />);
const loaded = () => waitFor(() =>
  expect(indexSelect().value).toBe("nifty500"));

beforeEach(() => {
  vi.clearAllMocks();
  api.getRegimeOptions.mockResolvedValue(OPTIONS);
});

describe("RegimeGatePanel — ratified live setup", () => {
  it("locks index and filter to the ratified setup unless research mode is on", async () => {
    setup(cycle(null));
    await loaded();

    expect(indexSelect().disabled).toBe(true);
    expect(filterSelect().disabled).toBe(true);
    fireEvent.click(screen.getByLabelText(/Research mode/));
    expect(indexSelect().disabled).toBe(false);
  });

  it("offers the advance for a ratified result on this cycle's week", async () => {
    setup(cycle(output()));
    await loaded();
    expect(screen.getByText("Acknowledge & proceed to Jerald Score")).toBeTruthy();
  });

  it.each([
    ["another filter", { filter_id: "always_green", filter_label: "Always GREEN (no filter)",
                         ratified_filter: false }],
    ["another index", { index_id: "nifty50", index_label: "NIFTY 50", ratified_index: false }],
    ["another week", { week_matches_cycle: false }],
  ])("offers no advance for a preview on %s", async (_name, over) => {
    const o = over as { index_id?: string; filter_id?: string };
    setup(cycle(output(over), { index_id: o.index_id ?? "nifty500",
                                filter_id: o.filter_id ?? "st_1_2_5" }));
    await waitFor(() => expect(api.getRegimeOptions).toHaveBeenCalled());

    expect(await screen.findByText(/Research preview — not the ratified setup/)).toBeTruthy();
    expect(screen.queryByText("Acknowledge & proceed to Jerald Score")).toBeNull();
  });

  it("turning research mode off puts the ratified index and filter back", async () => {
    setup(cycle(null));
    await loaded();

    fireEvent.click(screen.getByLabelText(/Research mode/));
    fireEvent.change(filterSelect(), { target: { value: "always_green" } });
    fireEvent.click(screen.getByLabelText(/Research mode/));    // off again
    expect(filterSelect().value).toBe("st_1_2_5");

    api.runPartA.mockResolvedValue(cycle(output()));
    fireEvent.click(screen.getByText("Run regime check"));
    await waitFor(() => expect(api.runPartA).toHaveBeenCalledWith("nifty500", "st_1_2_5"));
  });
});
