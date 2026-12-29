import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { resetSession } from "./api/awaySession";
import App from "./App";
import { loadSections } from "./sections/loadSections";

// Friday 2026-12-11, 10:00 local.
const NOW = new Date(2026, 11, 11, 10, 0, 0);

const TODAY = {
  date: "2026-12-11",
  in_window: true,
  items: [],
  tomorrow_preview: [],
  weather: null,
  sources: {
    weather: { available: false, as_of: null, stale: false },
    todoist: { available: false, as_of: null, stale: false },
    gcal: { available: false, as_of: null, stale: false },
  },
};

let almanacDays: number;
let engagement: Record<string, unknown>;

/** Without ratings the page order decides, so the tests below rank the cards. */
const rated = (card: string, action_rate: number) => ({
  card,
  views: 20,
  actions: 1,
  action_rate,
  first_seen: "2026-11-01",
  protected: false,
  dead: false,
  retired: false,
});

function bodies(): Record<string, unknown> {
  return {
    "/today": TODAY,
    "/almanac": {
      items: [{ id: "tax", title: "Tax return", url: "", date: "2026-12-20", days_until: almanacDays, approx: false }],
    },
    "/facts": {
      facts: [
        {
          key: "home-address",
          label: "Home is in Aarhus",
          where: "settings",
          where_detail: "",
          settings: [],
          dependents: ["weather"],
          review_interval_days: 90,
          last_confirmed_at: null,
          due_at: "2026-12-01",
          values: [],
          due: true,
        },
      ],
    },
    "/tasks/graveyard": {
      tasks: [{ id: "g1", content: "Sort the attic", postponements: 6, labels: [] }],
      by_label: [],
    },
    "/tasks/triage": {
      tasks: [{ id: "t1", content: "Call the plumber", due: null, priority: 1, labels: [], suggested: "2026-12-12" }],
      shortcuts: { tomorrow: "2026-12-12", weekend: "2026-12-12", next_week: "2026-12-14" },
      stale: false,
      trigger_time: "23:59",
      tomorrow_first: null,
    },
    "/edition": {
      available: true,
      date: "2026-12-11",
      title: "The Friday Edition",
      weekend: false,
      closing: "That is all.",
      stories: [{ headline: "A story", outlets: ["DR"], local: false, items: [] }],
    },
    "/night-shift": {
      since: "2026-12-10T00:00:00Z",
      until: "2026-12-11T08:00:00Z",
      shipped: [{ kind: "pr", number: 7, title: "Fix the thing", at: "2026-12-11T01:00:00Z", page: "github" }],
      new_records: [],
      failing: [],
      recovered: [],
      field_warnings: [],
    },
    "/reentry": {
      state: "before",
      window: { start: "2026-12-12", end: "2026-12-19", source: "calendar", title: "Trip" },
      day_one: false,
      before: { loans: [{ kind: "loan", title: "City of dragons", day: "2026-12-14", reason: null }], birthdays: [], tasks: [], weather: null },
      back: null,
    },
    "/ui-engagement": engagement,
  };
}

let requested: string[];
let guestActive: boolean;

// Load the lazy sections before the tests: on a busy host the first load can outlast a findBy wait.
beforeAll(loadSections, 60_000);
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
  requested = [];
  guestActive = false;
  almanacDays = 10;
  resetSession();
  // Last used long ago, so this load is an away session and the night shift line shows.
  localStorage.setItem("night-shift-last-active", "2026-12-01T10:00:00.000Z");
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
  localStorage.clear();
  resetSession();
  window.location.hash = "";
});

async function open(hash: string) {
  window.location.hash = hash;
  render(<App />);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

const UPKEEP_PATHS = ["/almanac", "/facts", "/tasks/graveyard", "/night-shift", "/reentry"];

const PRIVATE_REGIONS = ["Still true?", "Tasks you keep postponing", "Night shift", "Before you go"];

describe("Housekeeping topic page", () => {
  it("shows its cards when data is present", async () => {
    await open("#/t/upkeep");
    expect(await screen.findByRole("heading", { name: "Housekeeping" })).toBeInTheDocument();
    for (const name of [...PRIVATE_REGIONS, "Coming admin dates", "Triage"]) {
      expect(await screen.findByRole(name === "Triage" ? "navigation" : "region", { name }), name).toBeInTheDocument();
    }
    expect(screen.getByText("Tax return")).toBeInTheDocument();
    expect(screen.getByText("Home is in Aarhus")).toBeInTheDocument();
    expect(screen.getByText("Sort the attic")).toBeInTheDocument();
    expect(screen.getByText("City of dragons")).toBeInTheDocument();
    expect(screen.getByText("Triage (1)")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "The Edition" })).toBeNull();
  });

  it("hides the private cards in guest mode and keeps the public ones", async () => {
    guestActive = true;
    await open("#/t/upkeep");
    expect(await screen.findByRole("region", { name: "Coming admin dates" })).toBeInTheDocument();
    for (const name of PRIVATE_REGIONS) expect(screen.queryByRole("region", { name }), name).toBeNull();
    expect(screen.queryByRole("navigation", { name: "Triage" })).toBeNull();
  });

  it("keeps an admin date due within a week out of the More fold", async () => {
    engagement = { ...engagement, note_budget: 1, cards: [rated("graveyard", 0.9), rated("almanac", 0.1)] };
    almanacDays = 3;
    await open("#/t/upkeep");
    expect(await screen.findByRole("region", { name: "Coming admin dates" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^More \(/ })).toBeInTheDocument();
  });

  it("folds a date that is not due soon when the budget is tight", async () => {
    engagement = { ...engagement, note_budget: 1, cards: [rated("graveyard", 0.9), rated("almanac", 0.1)] };
    await open("#/t/upkeep");
    // The re-entry card is urgent; the single place goes to the better rated graveyard, so the admin date folds.
    await screen.findByRole("region", { name: "Before you go" });
    // The budget is applied once the engagement numbers have arrived.
    await waitFor(() => expect(screen.queryByRole("region", { name: "Coming admin dates" })).toBeNull());
    expect(screen.getByRole("button", { name: /^More \(/ })).toBeInTheDocument();
  });

  it("stays quiet when the lists are empty or the requests fail", async () => {
    const base = globalThis.fetch as unknown as (url: string, init?: RequestInit) => Promise<Response>;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url.startsWith("/almanac")) return new Response(JSON.stringify({ items: [] }));
        if (url === "/facts") return new Response("no", { status: 503 });
        return base(url, init);
      }),
    );
    await open("#/t/upkeep");
    await screen.findByText("Triage (1)");
    expect(screen.queryByRole("region", { name: "Coming admin dates" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Still true?" })).toBeNull();
  });

  it("requests none of its endpoints from the Day screen", async () => {
    await open("#/");
    expect(requested.length).toBeGreaterThan(0);
    // /night-shift is left out: the Sources row's "new" dots use it too (see App.firstPage.test.tsx).
    for (const path of UPKEEP_PATHS.filter((p) => p !== "/night-shift")) {
      expect(requested.filter((u) => u.split("?")[0] === path), path).toEqual([]);
    }
  });

  it("requests its endpoints on the topic page", async () => {
    await open("#/t/upkeep");
    for (const path of [...UPKEEP_PATHS, "/tasks/triage"]) {
      expect(requested.some((u) => u.split("?")[0] === path), path).toBe(true);
    }
  });
});
