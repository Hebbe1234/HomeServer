import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { StandingOrders } from "../api/standingOrders";
import StandingOrdersPage from "./StandingOrdersPage";

const order = (key: string, text: string, verdict: string, link: string | null, next: string | null) => ({
  key,
  text,
  link,
  next_fire_at: next,
  depends_on_source: null,
  verdict,
  since: "2026-12-01T05:35:00Z",
  checked_at: "2026-12-27T05:35:00Z",
});

const DATA: StandingOrders = {
  not_armed: 1,
  groups: [
    {
      kind: "tripwire",
      promises: [order("tripwire:1", "Tell me when petrol drops", "armed", "#/s/tripwires", null)],
    },
    {
      kind: "tap_timer",
      promises: [order("tap:2", "Laundry timer", "overdue", null, "2026-12-27T08:00:00Z")],
    },
  ],
};

function serve(body: unknown, ok = true) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok, status: ok ? 200 : 500, json: async () => body }));
}

beforeEach(() => vi.stubGlobal("fetch", vi.fn()));
afterEach(() => vi.unstubAllGlobals());

describe("StandingOrdersPage", () => {
  it("lists promises with verdict words and links the owning feature", async () => {
    serve(DATA);
    render(<StandingOrdersPage />);
    const link = await screen.findByRole("link", { name: /Tell me when petrol drops/ });
    expect(link).toHaveAttribute("href", "#/s/tripwires");
    expect(screen.getByText("armed")).toBeInTheDocument();
    expect(screen.getByText("overdue")).toBeInTheDocument();
    expect(screen.getByText("Laundry timer")).toBeInTheDocument();
    expect(screen.getByText("Next: when its data says so")).toBeInTheDocument();
  });

  it("says so when there are no promises", async () => {
    serve({ groups: [], not_armed: 0 });
    render(<StandingOrdersPage />);
    expect(await screen.findByText("No promises yet")).toBeInTheDocument();
  });

  it("shows the error state when the hub fails", async () => {
    serve({}, false);
    render(<StandingOrdersPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach Standing orders");
  });
});
