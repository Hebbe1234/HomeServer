import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../../App";

// Sunday 2026-12-13, 19:00 local: the week margin is due and the circle line shows.
const NOW = new Date(2026, 11, 13, 19, 0, 0);

const TODAY = {
  date: "2026-12-13",
  in_window: true,
  items: [],
  tomorrow_preview: [],
  weather: null,
  sources: {
    weather: { available: false, as_of: null, stale: false },
    todoist: { available: false, as_of: null, stale: false },
    gcal: { available: false, as_of: null, stale: false },
  },
  tripwires: [{ id: 5, text: "Petrol dropped under 12 kr", fired_at: "2026-12-13T08:00:00Z", fired_value: 11.9 }],
};

let birthdayDaysUntil: number;
let engagement: Record<string, unknown>;

function bodies(): Record<string, unknown> {
  return {
    "/today": TODAY,
    "/activities": {
      activities: [
        { id: 1, type: "running", name: "Morning run", started_at: "2026-12-13T08:00:00", distance_m: 5000, duration_s: 1800 },
      ],
      as_of: "2026-12-13T09:00:00Z",
      stale: false,
    },
    "/garmin/sleep": { days: [{ day: "2026-12-13", sleep_hours: 7.5 }], as_of: "2026-12-13T09:00:00Z", stale: false },
    "/welfare/status": { enabled: true, state: "nudge", hours_since_last_sign: 30 },
    "/checkins": { entries: [], today: null },
    "/cooling-off": { cooling_off_days: 14, saved_total: 0, open: [], decided: [] },
    "/birthdays": [
      { name: "Mette", date: "2026-12-20", days_until: birthdayDaysUntil, turning: 36, notes: null, gift_ideas: ["scarf"] },
    ],
    "/quest": {
      quest: {
        id: 3,
        status: "proposed",
        title: "Lantern walk at the harbour",
        kind: "walk",
        venue: "Harbour",
        starts_at: "2026-12-13T17:00:00Z",
        ends_at: null,
        url: null,
        price: null,
        reasons: [],
        can_swap: false,
      },
      alternative: null,
      reason: null,
    },
    "/worth-it/next": {
      card: { transaction_id: "tx1", date: "2026-12-01", amount: 450, category: "Dining", days_ago: 12 },
    },
    "/rhythms/overdue": {
      rhythms: [{ title: "Call mum", typical_days: 7, last_seen: "2026-11-20", overdue_ratio: 2.5, key: "call-mum" }],
    },
    "/circle": { people: [{ line: "Ida: it has been a while" }] },
    "/library": {
      loans: [{ id: "1", title: "City of dragons", due: "2026-12-20", overdue: false }],
      reservations: [],
      next_due: "2026-12-20",
      overdue_count: 0,
      ready_count: 0,
      reservations_total: 0,
      as_of: "2026-12-13T11:50:00Z",
      stale: false,
    },
    "/week-margin": {
      days: [{ day: "2026-12-14", free_minutes: 300, busy_minutes: 200 }],
      total_minutes: 1800,
      baseline_minutes: 2400,
      history_weeks: 8,
      squeezed: true,
      overloaded_day: null,
      blockers: [],
      candidates: [],
    },
    "/horizon": {
      next: { title: "Concert", date: "2026-12-30", days_until: 17, source: "calendar" },
      empty: false,
      empty_days: 0,
      calendar_stale: false,
      picks: [],
    },
    "/ui-engagement": engagement,
  };
}

let requested: string[];
let guestActive: boolean;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
  requested = [];
  guestActive = false;
  birthdayDaysUntil = 7;
  // A generous budget so every card shows; folding is covered by the NoteBudget tests.
  engagement = { window_days: 30, min_views: 5, grace_days: 7, cards: [], dead: [], retired: [], collapse_enabled: true, note_budget: 20 };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      requested.push(url);
      if (init?.method && init.method !== "GET") throw new Error(`unexpected ${init.method} ${url}`);
      if (url === "/guest-mode")
        return new Response(JSON.stringify({ active: guestActive, reason: guestActive ? "manual" : null, until: null }));
      const body = bodies()[url.split("?")[0] ?? url];
      return body === undefined ? new Response("{}", { status: 404 }) : new Response(JSON.stringify(body));
    }),
  );
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

async function open(hash: string) {
  window.location.hash = hash;
  render(<App />);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

const ME_PATHS = [
  "/activities",
  "/garmin/sleep",
  "/welfare/status",
  "/checkins",
  "/cooling-off",
  "/birthdays",
  "/quest",
  "/worth-it/next",
  "/rhythms/overdue",
  "/circle",
  "/library",
  "/week-margin",
  "/horizon",
];

const PRIVATE_REGIONS = ["Garmin", "Welfare", "Check-in", "Cooling-off drawer", "Birthdays", "Worth it?", "You asked me to watch"];

describe("Me topic page", () => {
  it("shows its cards when data is present", async () => {
    await open("#/t/me");
    expect(await screen.findByRole("heading", { name: "Me" })).toBeInTheDocument();
    expect(await screen.findByLabelText("Next to look forward to")).toBeInTheDocument();
    for (const name of [...PRIVATE_REGIONS, "Library", "Week ahead", "Side quest"]) {
      expect(await screen.findByRole("region", { name }), name).toBeInTheDocument();
    }
    expect(screen.getByText("Mette", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("City of dragons")).toBeInTheDocument();
    expect(screen.getByText("Petrol dropped under 12 kr")).toBeInTheDocument();
    expect(screen.getByText("Lantern walk at the harbour")).toBeInTheDocument();
    expect(screen.getByText("Ida: it has been a while")).toBeInTheDocument();
    expect(document.querySelector(".rhythm-note")).not.toBeNull();
    for (const slot of ["library", "garmin", "welfare", "checkin", "wish", "birthdays", "week-margin"]) {
      expect(document.querySelector(`[data-slot="${slot}"]`), slot).not.toBeNull();
    }
  });

  it("hides the private cards in guest mode and keeps the public ones", async () => {
    guestActive = true;
    await open("#/t/me");
    expect(await screen.findByRole("region", { name: "Library" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Week ahead" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Side quest" })).toBeInTheDocument();
    expect(screen.getByLabelText("Next to look forward to")).toBeInTheDocument();
    for (const name of PRIVATE_REGIONS) expect(screen.queryByRole("region", { name }), name).toBeNull();
    expect(document.querySelector(".rhythm-note")).toBeNull();
    expect(screen.queryByText("Ida: it has been a while")).toBeNull();
    expect(screen.queryByText(/gift idea/)).toBeNull();
  });

  it("keeps a birthday today or tomorrow out of the More fold", async () => {
    engagement = { ...engagement, note_budget: 1 };
    birthdayDaysUntil = 1;
    await open("#/t/me");
    expect(await screen.findByRole("region", { name: "Birthdays" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "More (4)" })).toBeInTheDocument();
  });

  it("folds a birthday that is not due soon when the budget is tight", async () => {
    engagement = { ...engagement, note_budget: 1 };
    await open("#/t/me");
    await screen.findByRole("region", { name: "Week ahead" });
    expect(screen.queryByRole("region", { name: "Birthdays" })).toBeNull();
    expect(screen.getByRole("button", { name: "More (5)" })).toBeInTheDocument();
  });

  it("stays quiet when the lists are empty or the requests fail", async () => {
    const base = globalThis.fetch as unknown as (url: string, init?: RequestInit) => Promise<Response>;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url.startsWith("/birthdays")) return new Response("[]");
        if (url === "/library") return new Response("no", { status: 503 });
        return base(url, init);
      }),
    );
    await open("#/t/me");
    await screen.findByRole("region", { name: "Garmin" });
    expect(screen.queryByRole("region", { name: "Birthdays" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Library" })).toBeNull();
  });

  it("requests none of its endpoints from the Day screen", async () => {
    await open("#/");
    expect(requested.length).toBeGreaterThan(0);
    for (const path of ME_PATHS) {
      expect(requested.filter((u) => u.split("?")[0] === path), path).toEqual([]);
    }
  });

  it("requests its endpoints on the topic page", async () => {
    await open("#/t/me");
    for (const path of ME_PATHS) {
      expect(requested.some((u) => u.split("?")[0] === path), path).toBe(true);
    }
  });
});
