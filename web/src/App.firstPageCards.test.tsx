import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { loadSections } from "./sections/loadSections";

// The owner wants the Library, the mood/energy check-in and the electricity and petrol prices on the first page.
let guestActive: boolean;

const FRESH_START = {
  offer: {
    id: 7,
    kind: "goal",
    name: "Run",
    days: 20,
    restart_target: 1,
    landmark: { kind: "month", date: "2026-12-11", label: "A new month" },
    message: "Today is a clean page. Restart 'Run' at half the old target?",
  },
};

const PARCEL = {
  id: 1,
  tracking_number: "RR1",
  carrier: null,
  label: "Shoes",
  status: "out_for_delivery",
  status_text: null,
  eta: null,
  last_event_at: null,
  delivered_at: null,
  archived: false,
  created_at: "2026-12-10T10:00:00Z",
};

const TRIP = {
  id: 1,
  name: "Lisbon",
  destination: "Lisbon",
  start_date: "2027-01-21",
  end_date: "2027-01-23",
  note: null,
  days_until: 23,
  status: "upcoming",
  packed: 7,
  pack_total: 18,
};

const BODIES: Record<string, unknown> = {
  "/prices": {
    hours: [{ start: "2026-12-11T12:00:00+01:00", dkk_per_kwh: 1.234 }],
    current: { start: "2026-12-11T12:00:00+01:00", dkk_per_kwh: 1.234 },
    window_hours: 3,
    cheapest_window: null,
    as_of: "2026-12-11T09:55:00Z",
    stale: false,
  },
  "/fuel": {
    days: [{ day: "2026-12-11", dkk_per_liter: 13.37 }],
    current: { day: "2026-12-11", dkk_per_liter: 13.37 },
    label: "Benzin 95",
    as_of: "2026-12-11T06:00:00Z",
    stale: false,
  },
  "/checkins": { entries: [], today: null },
  "/library": {
    loans: [{ id: "1", title: "City of dragons", due: "2026-12-20", overdue: false }],
    reservations: [],
    next_due: "2026-12-20",
    overdue_count: 0,
    ready_count: 0,
    reservations_total: 0,
    as_of: "2026-12-11T09:50:00Z",
    stale: false,
  },
};

beforeAll(loadSections, 60_000);
beforeEach(() => {
  guestActive = false;
  BODIES["/fresh-start"] = FRESH_START;
  delete BODIES["/parcels"];
  delete BODIES["/trips"];
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 11, 10, 0, 0));
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      const path = url.split("?")[0] ?? url;
      if (path === "/guest-mode")
        return new Response(JSON.stringify({ active: guestActive, reason: guestActive ? "manual" : null, until: null }));
      if (path === "/today")
        return new Response(
          JSON.stringify({
            date: "2026-12-11",
            in_window: true,
            items: [],
            tomorrow_preview: [],
            weather: null,
            sources: {
              weather: { available: true, as_of: "2026-12-11T09:00:00Z", stale: false },
              todoist: { available: true, as_of: "2026-12-11T09:00:00Z", stale: false },
              gcal: { available: true, as_of: "2026-12-11T09:00:00Z", stale: false },
            },
            guest: { active: guestActive, reason: guestActive ? "manual" : null, until: null },
          }),
        );
      const body = BODIES[path];
      return body === undefined ? new Response("{}", { status: 404 }) : new Response(JSON.stringify(body));
    }),
  );
  window.location.hash = "#/";
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

async function open() {
  render(<App />);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(1_000);
  });
}

describe("the first page sidebar cards", () => {
  it("shows the prices, the library and the check-in", async () => {
    await open();
    expect(document.querySelector('[data-slot="price"]')).not.toBeNull();
    expect(screen.getByText("123")).toBeInTheDocument(); // electricity price
    expect(screen.getByRole("region", { name: "Library" })).toBeInTheDocument();
    expect(screen.getByText("City of dragons")).toBeInTheDocument();
    expect(document.querySelector('[data-slot="checkin"]')).not.toBeNull();
    for (const slot of ["price", "library", "checkin"]) {
      expect(document.querySelector(`aside.side [data-slot="${slot}"]`), slot).not.toBeNull(); // in the sidebar
    }
  });

  it("hides the private check-in in guest mode and keeps the public cards", async () => {
    guestActive = true;
    await open();
    expect(screen.getByRole("region", { name: "Library" })).toBeInTheDocument();
    expect(document.querySelector('[data-slot="price"]')).not.toBeNull();
    expect(document.querySelector('[data-slot="checkin"]')).toBeNull();
  });

  it("shows the fresh-start card in the main column and hides it in guest mode", async () => {
    await open();
    expect(screen.getByText("Today is a clean page. Restart 'Run' at half the old target?")).toBeInTheDocument();
    expect(document.querySelector('main [data-slot="fresh-start"]')).not.toBeNull();
  });

  it("has no fresh-start card when the hub has no offer", async () => {
    BODIES["/fresh-start"] = { offer: null };
    await open();
    expect(screen.queryByRole("region", { name: "Fresh start" })).toBeNull();
  });

  it("shows the parcels card only when a parcel is active, and hides it in guest mode", async () => {
    BODIES["/parcels"] = [PARCEL];
    await open();
    expect(document.querySelector('aside.side [data-slot="parcels"]')).not.toBeNull();
    expect(screen.getByText("Out for delivery today: Shoes")).toBeInTheDocument();
  });

  it("has no parcels card without an active parcel", async () => {
    BODIES["/parcels"] = [{ ...PARCEL, status: "delivered" }];
    await open();
    expect(document.querySelector('[data-slot="parcels"]')).toBeNull();
  });

  it("hides the parcels card in guest mode", async () => {
    BODIES["/parcels"] = [PARCEL];
    guestActive = true;
    await open();
    expect(document.querySelector('[data-slot="parcels"]')).toBeNull();
  });

  it("shows the trip card within 60 days and hides it in guest mode", async () => {
    BODIES["/trips"] = [TRIP];
    await open();
    expect(document.querySelector('aside.side [data-slot="trip"]')).not.toBeNull();
    expect(screen.getByText("7 of 18 packed")).toBeInTheDocument();
  });

  it("has no trip card when the next trip is more than 60 days away", async () => {
    BODIES["/trips"] = [{ ...TRIP, days_until: 61 }];
    await open();
    expect(document.querySelector('[data-slot="trip"]')).toBeNull();
  });

  it("hides the trip card in guest mode", async () => {
    BODIES["/trips"] = [TRIP];
    guestActive = true;
    await open();
    expect(document.querySelector('[data-slot="trip"]')).toBeNull();
  });

  it("hides the fresh-start card in guest mode", async () => {
    guestActive = true;
    await open();
    expect(screen.queryByRole("region", { name: "Fresh start" })).toBeNull();
  });
});
