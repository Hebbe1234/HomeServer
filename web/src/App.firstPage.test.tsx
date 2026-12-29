import { act, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { registerSourcePage } from "./pages/registry";
import { loadSections } from "./sections/loadSections";

// A registered source page, so the Sources row asks for new records.
registerSourcePage({ id: "letterboxd", label: "Films", Page: () => null });

// Lock-in for the lean first page (epic #1361): the Day screen asks the hub for these, and only these.
// A card that moved to a topic page must not leave its data hook behind on `#/`.
const ALLOWED = new Set([
  "/today", // the day's items (also carries guest mode and source notes)
  "/brief", // the daily brief card
  "/edition", // the News button under Sources (none when off or not built)
  "/attention", // the attention line under the brief
  "/weather/current", // the sidebar's live weather
  "/server/health", // the health note
  "/sources/badges", // the Sources row
  "/night-shift", // the Sources row's "new" dots (useNewSources), not the Night shift card
  "/library", // the Library card
  "/checkins", // the mood and energy check-in
  "/prices", // electricity price
  "/fuel", // petrol price
  "/news/breaking", // the breaking-news banner (one small request, no banner when empty)
  "/tasks/triage", // the evening triage auto-open (Day screen behaviour, not the card)
  "/fresh-start", // the fresh-start card on a landmark day (one small request, no card when empty)
  "/standing-orders", // the one-line note when a promise is not armed (hidden when all are)
  "/parcels", // the "On its way" card (one small request, no card when nothing is active)
  "/trips", // the trip countdown card (one small request, no card with no trip within 60 days)
  "/ui/layout", // the saved arrangement: which sections are on which page
  "/guest-mode", // whether private sections may be shown
]);
const MAX_DISTINCT = 20;

let requested: string[];

beforeAll(loadSections, 60_000);
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 11, 11, 10, 0, 0));
  requested = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      requested.push(url);
      if (init?.method && init.method !== "GET") throw new Error(`unexpected ${init.method} ${url}`);
      if (url === "/guest-mode") return new Response(JSON.stringify({ active: false, reason: null, until: null }));
      if (url.split("?")[0] === "/sources/badges")
        return new Response(JSON.stringify([{ id: "letterboxd", label: "Films", count: null, stale: false, error: null, enabled: true }]));
      if (url.split("?")[0] === "/edition")
        return new Response(JSON.stringify({ available: true, title: "The Edition", weekend: false, closing: "", date: "2026-12-11", stories: [] }));
      return new Response("{}", { status: 404 });
    }),
  );
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("the first page", () => {
  it("requests only the lean set of endpoints", async () => {
    window.location.hash = "#/";
    render(<App />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000);
    });
    const paths = [...new Set(requested.map((u) => u.split("?")[0] ?? u))].sort();
    expect(paths).toContain("/night-shift"); // the badge row really did ask, so the allowlist is exercised
    expect(paths.filter((p) => !ALLOWED.has(p))).toEqual([]);
    expect(paths.length).toBeLessThanOrEqual(MAX_DISTINCT);
  });

  it("has the News button under Sources", async () => {
    window.location.hash = "#/";
    render(<App />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000);
    });
    expect(screen.getByRole("link", { name: "News 0" })).toHaveAttribute("href", "#/edition");
  });
});

describe("the wish button", () => {
  it("is on the first page without fetching the drawer", async () => {
    window.location.hash = "#/";
    render(<App />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000);
    });
    expect(screen.getByRole("button", { name: "I want this" })).toBeInTheDocument();
    expect(requested.filter((u) => u.startsWith("/cooling-off"))).toEqual([]);
  });

  it("sits next to Access in the admin row", async () => {
    window.location.hash = "#/";
    render(<App />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000);
    });
    const row = screen.getByRole("navigation", { name: "Admin" });
    const items = within(row).getAllByRole("listitem");
    expect(items.map((li) => li.textContent).slice(-2)).toEqual(["Access", "I want this"]);
  });
});
