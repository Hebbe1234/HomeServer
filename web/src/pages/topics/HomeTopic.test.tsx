import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../../App";

// Monday 2026-12-07, 12:00 local: the shipped card is due, the pocket window is open.
const NOW = new Date(2026, 11, 7, 12, 0, 0);
const HOUR = 3_600_000;

const BODIES: Record<string, unknown> = {
  "/pocket": {
    items: [{ kind: "always", text: "Umbrella", reason: "rain at 15:00" }],
    leave_by: new Date(NOW.getTime() + HOUR).toISOString(),
    show_from: new Date(NOW.getTime() - HOUR).toISOString(),
    return_time: new Date(NOW.getTime() + 8 * HOUR).toISOString(),
    leave_by_source: "typical",
    return_time_source: "typical",
  },
  "/prices": {
    hours: [{ start: "2026-12-07T12:00:00+01:00", dkk_per_kwh: 1.234 }],
    current: { start: "2026-12-07T12:00:00+01:00", dkk_per_kwh: 1.234 },
    window_hours: 3,
    cheapest_window: null,
    as_of: "2026-12-07T11:55:00Z",
    stale: false,
  },
  "/commute": {
    directions: [
      {
        direction: "work_to_home",
        latest: { observed_at: "2026-12-07T10:55:00Z", travel_seconds: 1500, delay_seconds: 0 },
        typical_now: null,
        delta_seconds: null,
        age_minutes: 5,
        live: false,
        verdict: null,
        next_typical: null,
      },
    ],
    as_of: "2026-12-07T10:55:00Z",
    stale: false,
  },
  "/streaming/now": {
    films: [{ title: "Stalker", services: ["MUBI"] }],
    attribution: "JustWatch",
    as_of: "2026-12-07T10:55:00Z",
    stale: false,
  },
  "/arr": {
    arrived: [{ service: "radarr", title: "Heat", subtitle: "1995", at: null }],
    upcoming: [],
    downloading: 0,
    disk: null,
    as_of: "2026-12-07T10:55:00Z",
    stale: false,
  },
  "/shipped": {
    week: "2026-W50",
    items: [{ area: "web", sentence: "Topic pages arrived", link: null }],
    generated_at: "2026-12-07T06:00:00Z",
    dismissed: false,
  },
  "/pet": {
    mood: "hungry",
    cause: "Nothing fed it today",
    meters: [],
    as_of: "2026-12-07T10:55:00Z",
    streak: 0,
    longest_streak: 0,
    accessories: [],
  },
};

let requested: string[];
let guestActive: boolean;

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
      if (url.startsWith("/fuel"))
        return new Response(
          JSON.stringify({
            days: [{ day: "2026-12-07", dkk_per_liter: 13.37 }],
            current: { day: "2026-12-07", dkk_per_liter: 13.37 },
            label: "Benzin 95",
            as_of: "2026-12-07T06:00:00Z",
            stale: false,
          }),
        );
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

const HOME_PATHS = ["/pocket", "/prices", "/fuel", "/commute", "/film-night", "/streaming/now", "/arr", "/shelf-trim", "/shipped", "/pet"];

describe("Today & home topic page", () => {
  it("shows its cards when data is present", async () => {
    await open("#/t/home");
    expect(await screen.findByRole("heading", { name: "Today & home" })).toBeInTheDocument();
    expect(await screen.findByRole("region", { name: "Take with you" })).toBeInTheDocument();
    expect(screen.getByText("Umbrella")).toBeInTheDocument();
    expect(screen.getByText("123")).toBeInTheDocument(); // electricity price
    expect(screen.getByRole("region", { name: "Commute" })).toBeInTheDocument();
    expect(screen.getByText(/New on your shelf: Heat/)).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "New this week" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Box pet" })).toBeInTheDocument();
    expect(document.querySelector('[data-slot="pet"]')).not.toBeNull();
    expect(document.querySelector('[data-slot="prices"]')).not.toBeNull();
  });

  it("shows the film night card on a Friday", async () => {
    vi.setSystemTime(new Date(2026, 11, 11, 12, 0, 0));
    await open("#/t/home");
    expect(await screen.findByText(/New on your services: Stalker \(MUBI\)/)).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Film night" })).toBeInTheDocument();
  });

  it("hides the private pocket card in guest mode, and keeps the public ones", async () => {
    guestActive = true;
    await open("#/t/home");
    expect(await screen.findByRole("region", { name: "Commute" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Take with you" })).toBeNull();
    expect(screen.queryByText("Umbrella")).toBeNull();
  });

  it("requests none of its endpoints from the Day screen", async () => {
    await open("#/");
    expect(requested.length).toBeGreaterThan(0);
    for (const path of HOME_PATHS) {
      expect(requested.filter((u) => u.split("?")[0] === path)).toEqual([]);
    }
  });

  it("requests its endpoints on the topic page", async () => {
    await open("#/t/home");
    for (const path of HOME_PATHS) {
      expect(requested.some((u) => u.split("?")[0] === path), path).toBe(true);
    }
  });
});
