import { cleanup, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { StandingOrders } from "../../api/standingOrders";
import { isPrivateCard } from "../../sensitivity";
import { LayoutPage } from "../LayoutPage";
import { showSections } from "../showSections";
import { calls, fakeHub, json, renderWith, settle } from "../testHub";
import { ordersCatalog } from "./catalog";
import { OrdersNotice } from "../notices";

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
    { kind: "tripwire", promises: [order("tripwire:1", "Tell me when petrol drops", "armed", "#/s/tripwires", null)] },
    { kind: "tap_timer", promises: [order("tap:2", "Laundry timer", "overdue", null, "2026-12-27T08:00:00Z")] },
  ],
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const show = (view: "mini" | "medium" | "full" = "full", always = false) =>
  showSections(ordersCatalog, ["promises"], { view, always, notice: <OrdersNotice /> });

describe("the promises section", () => {
  it("lists promises with verdict words and links the owning feature", async () => {
    fakeHub({ "/standing-orders": () => json(DATA) });
    await show();
    expect(await screen.findByRole("link", { name: /Tell me when petrol drops/ })).toHaveAttribute("href", "#/s/tripwires");
    expect(screen.getByText("armed")).toBeInTheDocument();
    expect(screen.getByText("overdue")).toBeInTheDocument();
    expect(screen.getByText("Laundry timer")).toBeInTheDocument();
    expect(screen.getByText("Next: when its data says so")).toBeInTheDocument();
  });

  it("draws the mini view in two short lines", async () => {
    fakeHub({ "/standing-orders": () => json(DATA) });
    await show("mini");
    const region = screen.getByRole("region", { name: "Promises" });
    expect(region).toHaveTextContent("2 promises");
    expect(region).toHaveTextContent("1 not armed");
  });

  it("draws the medium view as the full one", async () => {
    fakeHub({ "/standing-orders": () => json(DATA) });
    await show("medium");
    expect(screen.getByText("Laundry timer")).toBeInTheDocument();
  });

  it("says so when there are no promises, and draws nothing itself", async () => {
    fakeHub({ "/standing-orders": () => json({ groups: [], not_armed: 0 }) });
    const { container } = await show();
    expect(screen.getByText("No promises yet")).toBeInTheDocument();
    expect(container.querySelector(".slot")).toBeNull();
  });

  it("shows the error state when the hub fails, in every view", async () => {
    fakeHub({ "/standing-orders": () => json({}, 500) });
    for (const view of ["mini", "medium", "full"] as const) {
      const { container } = await show(view);
      expect(screen.getByRole("alert")).toHaveTextContent("Could not reach Standing orders");
      expect(container.querySelector(".slot")).toBeNull();
      cleanup();
    }
  });

  it("asks the hub once", async () => {
    const hub = fakeHub({ "/standing-orders": () => json(DATA) });
    await show();
    expect(calls(hub, "/standing-orders")).toBe(1);
  });

  it("is private, in the catalog and in the sensitivity list: a guest gets nothing and nothing is asked", async () => {
    expect(ordersCatalog.every((m) => m.private)).toBe(true);
    expect(isPrivateCard("promises")).toBe(true);
    for (const view of ["mini", "medium", "full"] as const) {
      const hub = fakeHub({
        "/guest-mode": () => json({ active: true, reason: null, until: null }),
        "/standing-orders": () => json(DATA),
      });
      const { container } = await show(view, true);
      expect(container.textContent).toBe("");
      expect(calls(hub, "/standing-orders")).toBe(0);
      cleanup();
    }
  });

  it("gives a guest nothing on the Standing orders page", async () => {
    const hub = fakeHub({
      "/guest-mode": () => json({ active: true, reason: null, until: null }),
      "/standing-orders": () => json(DATA),
    });
    await renderWith(ordersCatalog, <LayoutPage id="standing-orders" notice={<OrdersNotice />} />);
    await settle();
    expect(screen.getByText(/Nothing to show while guest mode is on/)).toBeInTheDocument();
    expect(screen.queryByText("Laundry timer")).toBeNull();
    expect(calls(hub, "/standing-orders")).toBe(0);
  });

  it("can be drawn twice without a repeated id", async () => {
    fakeHub({ "/standing-orders": () => json(DATA) });
    const { container } = await showSections(ordersCatalog, ["promises", "promises"]);
    const ids = [...container.querySelectorAll("[id]")].map((e) => e.id);
    expect(new Set(ids).size).toBe(ids.length);
  });
});
