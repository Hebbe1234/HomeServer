import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ShipClock } from "../api/shipClock";
import ShipWhatIfMarker from "./ShipWhatIfMarker";

const clock = (status: ShipClock["status"], message: string): ShipClock => ({
  status,
  message,
  hint: null,
  throughput_per_day: 4,
  queue: 14,
  stalled_human: 0,
  days_low: 2,
  days_high: 4,
  finish_from: "2026-12-11",
  finish_to: "2026-12-13",
  amber: false,
});

function install(body: unknown, ok = true) {
  const fn = vi.fn(async () => new Response(JSON.stringify(body), { status: ok ? 200 : 500 }));
  vi.stubGlobal("fetch", fn);
  return fn;
}
afterEach(() => vi.unstubAllGlobals());

describe("ShipWhatIfMarker", () => {
  it("shows the band before and after approving", async () => {
    const fn = install({
      ideas: 2,
      before: clock("ok", "Everything approved lands Fri to Sun; 14 issues queued."),
      after: clock("ok", "Everything approved lands Mon to Tue; 22 issues queued."),
    });
    render(<ShipWhatIfMarker ideas={2} />);
    expect(await screen.findByText(/Fri to Sun/)).toBeInTheDocument();
    expect(screen.getByText(/Mon to Tue/)).toBeInTheDocument();
    expect(fn).toHaveBeenCalledWith("/ship-clock/what-if?ideas=2", expect.anything());
  });

  it("renders nothing without enough data or when the hub fails", async () => {
    install({ ideas: 1, before: clock("not_enough_data", "Not enough data"), after: clock("not_enough_data", "Not enough data") });
    const { container } = render(<ShipWhatIfMarker ideas={1} />);
    await vi.waitFor(() => expect(globalThis.fetch).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
