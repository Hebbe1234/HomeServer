import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ShipClock } from "../../api/shipClock";
import { json } from "../testHub";
import { showPanel } from "./panelTestUtil";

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

describe("ship-clock", () => {
  it("full: the band without amber, and on track", async () => {
    await showPanel("ship-clock", "full", { "/ship-clock": () => json(base) });
    expect(await screen.findByText(/lands Fri to Sun/)).toBeInTheDocument();
    expect(screen.getByLabelText("Ship clock")).toHaveAttribute("data-amber", "false");
    expect(screen.getByText("on track")).toBeInTheDocument();
    expect(screen.queryByLabelText("needs attention")).toBeNull();
  });

  it("full: turns amber, with the dot, when the finish is more than a week away", async () => {
    await showPanel("ship-clock", "full", {
      "/ship-clock": () => json({ ...base, amber: true, message: "Everything approved lands in 9 days." }),
    });
    const text = await screen.findByText(/Over a week out/);
    expect(text).toHaveStyle({ color: "#b45309" });
    expect(screen.getByLabelText("Ship clock")).toHaveAttribute("data-amber", "true");
    expect(screen.getByLabelText("needs attention")).toBeInTheDocument();
  });

  it("mini: the status in words and the message, cut", async () => {
    await showPanel("ship-clock", "mini", { "/ship-clock": () => json({ ...base, amber: true }) });
    expect(await screen.findByText("Over a week out")).toBeInTheDocument();
    expect(screen.getByText(/^Everything approved lands Fri to Sun/)).toBeInTheDocument();
  });

  it("shows the empty-queue hint in full", async () => {
    await showPanel("ship-clock", "full", {
      "/ship-clock": () =>
        json({ ...base, status: "empty", message: "Nothing is queued.", hint: "The queue is empty: approve an idea so the agents have work." }),
    });
    expect(await screen.findByText(/approve an idea/)).toBeInTheDocument();
  });

  it("draws nothing with not enough data, or when the hub fails", async () => {
    const { fetched } = await showPanel("ship-clock", "full", {
      "/ship-clock": () => json({ ...base, status: "not_enough_data", message: "Not enough data" }),
    });
    await vi.waitFor(() => expect(fetched).toHaveBeenCalled());
    expect(screen.queryByLabelText("Ship clock")).toBeNull();
    await waitFor(() => expect(screen.queryByText("on track")).toBeNull());
    const failed = await showPanel("ship-clock", "full", { "/ship-clock": () => json({}, 500) });
    await vi.waitFor(() => expect(failed.fetched).toHaveBeenCalled());
    expect(screen.queryByLabelText("Ship clock")).toBeNull();
  });
});
