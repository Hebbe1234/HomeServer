import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { loadSections } from "./sections/loadSections";

// Monday 2026-12-07, 12:00 local.
const NOW = new Date(2026, 11, 7, 12, 0, 0);

const BODIES: Record<string, unknown> = {
  "/presence/fresh-air": {
    streak_days: 3,
    text: "Three days indoors: a walk at 13:00?",
    starts_at: null,
    ends_at: null,
  },
  "/light": {
    status: "slot",
    daylight_hours: 7,
    text: "Best light: 11:40-12:20",
    starts_at: null,
    ends_at: null,
    cloud_pct: 35,
    free_minutes: 20,
  },
  "/calendar/bridge-days": { line: "Fri 18 Dec is a bridge day" },
  "/nature": { status: "ok", as_of: null, notable: null, top_species: [], note: "A kingfisher was seen nearby" },
  "/novelty": { status: "ok", index: 1, line: null, low_weeks: 3, note: "Three quiet weeks: try something new", nudge: null },
  "/weather/unusual": [
    { day: "2026-12-07", direction: "cold", temp_c: -6, median_c: 2, phrase: "Coldest 7 December since 2010" },
  ],
  "/fjord": { status: "ok", level_cm: 90, unusual: true, line: "The fjord is unusually high" },
  "/meter": { status: "ok", weak_fit: false, forecast_month_dkk: 900, line: "Electricity runs high this month" },
  "/sky-tonight": {
    kind: "stars",
    window_start: "2026-12-07T20:00:00Z",
    window_end: "2026-12-07T23:00:00Z",
    max_kp: null,
    cloud_pct: 5,
    moon_phase: "new",
    moon_illumination: 0,
    moon_set: null,
    free: true,
  },
  // A generous budget so every card shows; folding is covered by the NoteBudget tests.
  "/ui-engagement": { cards: [], retired: [], note_budget: 20, min_views: 5 },
};

let requested: string[];
let guestActive: boolean;

// Load the lazy sections before the tests: on a busy host the first load can outlast a findBy wait.
beforeAll(loadSections, 60_000);
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
  requested = [];
  guestActive = false;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      requested.push(url);
      if (url === "/guest-mode")
        return new Response(JSON.stringify({ active: guestActive, reason: guestActive ? "manual" : null, until: null }));
      const body = BODIES[url.split("?")[0] ?? url];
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

const OUTDOORS_PATHS = [
  "/presence/fresh-air",
  "/light",
  "/calendar/bridge-days",
  "/nature",
  "/novelty",
  "/weather/unusual",
  "/fjord",
  "/meter",
  "/sky-tonight",
];

describe("Outdoors topic page", () => {
  it("shows its cards when data is present", async () => {
    await open("#/t/outdoors");
    expect(await screen.findByRole("heading", { name: "Outdoors" })).toBeInTheDocument();
    expect(await screen.findByRole("region", { name: "Fresh air" })).toBeInTheDocument();
    for (const name of ["Light", "Bridge day", "Nature", "Novelty", "Unusual weather", "Fjord", "Electricity", "Sky tonight"]) {
      expect(screen.getByRole("region", { name }), name).toBeInTheDocument();
    }
    expect(screen.getByText("Coldest 7 December since 2010")).toBeInTheDocument();
    for (const slot of ["fresh-air", "light", "bridge-day", "nature", "novelty", "unusual", "fjord", "meter", "sky"]) {
      expect(document.querySelector(`[data-slot="${slot}"]`), slot).not.toBeNull();
    }
  });

  it("keeps these public cards in guest mode", async () => {
    guestActive = true;
    await open("#/t/outdoors");
    expect(await screen.findByRole("region", { name: "Fresh air" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Sky tonight" })).toBeInTheDocument();
  });

  it("requests none of its endpoints from the Day screen", async () => {
    await open("#/");
    expect(requested.length).toBeGreaterThan(0);
    for (const path of OUTDOORS_PATHS) {
      expect(requested.filter((u) => u.split("?")[0] === path), path).toEqual([]);
    }
  });

  it("requests its endpoints on the topic page", async () => {
    await open("#/t/outdoors");
    for (const path of OUTDOORS_PATHS) {
      expect(requested.some((u) => u.split("?")[0] === path), path).toBe(true);
    }
  });
});
