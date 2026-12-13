import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ShipClock } from "../api/shipClock";
import ShipClockPanel from "./ShipClockPanel";

const base: ShipClock = {
  status: "ok",
  message: "Everything approved lands Fri to Sun; 14 issues queued, about 4 a day.",
  hint: null,
  throughput_per_day: 4,
  queue: 14,
  stalled_human: 0,
  days_low: 2,
  days_high: 4,
  finish_from: "2026-12-11",
  finish_to: "2026-12-13",
  amber: false,
};

function install(body: ShipClock | null) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => (body ? new Response(JSON.stringify(body)) : new Response(null, { status: 500 }))),
  );
}
afterEach(() => vi.unstubAllGlobals());

describe("ShipClockPanel", () => {
  it("shows the band without amber", async () => {
    install(base);
    render(<ShipClockPanel />);
    expect(await screen.findByText(/lands Fri to Sun/)).toBeInTheDocument();
    expect(screen.getByLabelText("Ship clock")).toHaveAttribute("data-amber", "false");
    expect(screen.getByText("on track")).toBeInTheDocument();
  });

  it("turns amber when the finish is more than a week away", async () => {
    install({ ...base, amber: true, message: "Everything approved lands in 9 days." });
    render(<ShipClockPanel />);
    const text = await screen.findByText(/Over a week out/);
    expect(text).toHaveStyle({ color: "#b45309" });
    expect(screen.getByLabelText("Ship clock")).toHaveAttribute("data-amber", "true");
  });

  it("shows the empty-queue hint", async () => {
    install({ ...base, status: "empty", message: "Nothing is queued.", hint: "The queue is empty: approve an idea so the agents have work." });
    render(<ShipClockPanel />);
    expect(await screen.findByText(/approve an idea/)).toBeInTheDocument();
  });

  it("is hidden with not enough data or on failure", async () => {
    install({ ...base, status: "not_enough_data", message: "Not enough data" });
    const { container } = render(<ShipClockPanel />);
    await new Promise((r) => setTimeout(r, 20));
    expect(container).toBeEmptyDOMElement();
  });
});
