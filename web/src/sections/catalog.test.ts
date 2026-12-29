import { describe, expect, it } from "vitest";

import { SENSITIVITY } from "../sensitivity";
import { catalog } from "./catalog";
import { BUILTIN_PAGES } from "./pages";

/** The default arrangement: today's site, area by area, top to bottom. */
const DEFAULT: Record<string, string[]> = {
  "front:side": ["clock", "weather", "price", "library", "parcels", "trip", "checkin"],
  "front:main": [
    "standing-orders", "search", "brief", "attention", "fresh-start", "guest-chip",
    "timeline", "tomorrow-preview", "page-buttons", "sources", "admin-links", "source-notes",
  ],
  home: ["pocket", "sealed", "commute", "detour", "film-night", "arr-shelf", "stockpile", "shipped", "meals", "home-more"],
  outdoors: ["fresh-air", "light", "bridge-day", "nature", "novelty", "unusual", "fjord", "meter", "sky"],
  me: ["tripwires", "week-margin", "garmin", "welfare", "wish", "birthday", "horizon", "worth-it", "rhythms", "circle"],
  upkeep: ["night-shift", "reentry", "triage", "almanac", "facts", "graveyard", "dark-launches"],
  github: ["dev-counts", "dev-history", "claude-usage", "agent-yield"],
  parcels: ["parcels-list", "parcels-add"],
  ynab: ["ynab-left", "ynab-wishes", "ynab-notes", "ynab-groups", "ynab-accounts", "ynab-upcoming", "ynab-subscriptions"],
  library: ["library-loans", "library-reservations"],
  whats_on: ["whats-on"],
  weather: ["forecast-skill"],
  goals: ["goals-list"],
  trips: ["trips-head", "trips-bookings", "trips-weather", "trips-packing", "trips-others", "trips-new"],
  network: ["network-line", "network-online", "network-offline"],
  instapaper: ["instapaper-list", "instapaper-rescued"],
  notes: ["notes-list"],
  gaps: ["gaps-grid"],
  "standing-orders": ["promises"],
  storygraph: ["books-reading", "books-finished"],
  edition: ["edition-stories"],
  triage: ["triage-moot", "triage-stack"],
  person: ["person-birthday", "person-gifts", "person-meetings", "person-events"],
  admin: ["idea-review", "idea-list", "idea-add", "box-pet", "field-warnings", "facts-ledger", "dead-series", "dead-cards", "wish-gaps", "papercuts", "tap-tags", "pruning-review", "idea-autopsy", "retyped", "circle-people", "unblock-desk", "ship-clock", "taste-ledger", "admin-more", "admin-token"],
  inbox: ["inbox-queue"],
  backlog: ["backlog-add", "backlog-queue"],
  access: ["access-sessions", "access-feed", "access-tokens", "access-exposure"],
  media: ["media-finder", "media-hero", "media-local-movies", "media-local-series", "media-series-lists", "media-streaming", "media-watchlist", "media-year", "media-watched", "media-contrarian"],
  "media-storage": ["media-leaving", "media-storage-view"],
  engine: ["engine-feed", "engine-lamps", "engine-vitals"],
  meals: ["meals-week", "meals-grocery"],
  shipped: ["shipped-log"],
  "away-details": ["away-shipped", "away-records", "away-hiccups"],
  away: ["away-settings"],
};
const NOT_SHOWN = ["wish-add"];
const ids = catalog.map((m) => m.id);

describe("the section catalog", () => {
  it("has 146 unique ids the hub accepts", () => {
    expect(ids).toHaveLength(146);
    expect(new Set(ids).size).toBe(146);
    // The narrower rule of src/homeserver/api/ui_events.py, which refuses a whole batch for one bad id.
    for (const id of ids) expect(id).toMatch(/^[a-z0-9-]{1,40}$/);
  });

  it("puts every section in its default place, in today's order", () => {
    for (const [area, expected] of Object.entries(DEFAULT)) {
      expect(catalog.filter((m) => m.area === area).map((m) => m.id), area).toEqual(expected);
    }
    expect(catalog.filter((m) => m.area === null).map((m) => m.id)).toEqual(NOT_SHOWN);
    expect(ids).toEqual([
      ...DEFAULT["front:side"]!, ...DEFAULT["front:main"]!, ...NOT_SHOWN,
      ...DEFAULT.home!, ...DEFAULT.outdoors!, ...DEFAULT.me!, ...DEFAULT.upkeep!, ...DEFAULT.github!, ...DEFAULT.parcels!, ...DEFAULT.ynab!, ...DEFAULT.library!,
      ...DEFAULT.whats_on!, ...DEFAULT.weather!, ...DEFAULT.goals!, ...DEFAULT.trips!, ...DEFAULT.network!, ...DEFAULT.instapaper!, ...DEFAULT.notes!, ...DEFAULT.gaps!,
      ...DEFAULT["standing-orders"]!, ...DEFAULT.storygraph!, ...DEFAULT.edition!, ...DEFAULT.triage!, ...DEFAULT.person!, ...DEFAULT.admin!, ...DEFAULT.inbox!, ...DEFAULT.backlog!, ...DEFAULT.access!,
      ...DEFAULT.media!, ...DEFAULT["media-storage"]!,
      ...DEFAULT.engine!, ...DEFAULT.meals!, ...DEFAULT.shipped!, ...DEFAULT["away-details"]!, ...DEFAULT.away!,
    ]);
  });

  it("has no default place outside the front page and the built-in pages", () => {
    const areas = new Set(["front:side", "front:main", ...BUILTIN_PAGES.map((p) => p.id)]);
    for (const m of catalog) if (m.area !== null) expect(areas, m.id).toContain(m.area);
  });

  it("gives every section its own label", () => {
    const seen = new Map<string, string>();
    for (const m of catalog) {
      const label = m.label.toLowerCase();
      expect(
        seen.get(label),
        `${m.id} and ${seen.get(label)} are both "${m.label}": on the Arrange page and its Move menu they could not be told apart`,
      ).toBeUndefined();
      seen.set(label, m.id);
    }
  });

  it("has every section on the guest mode list, saying the same about what is private", () => {
    for (const m of catalog) expect(SENSITIVITY[m.id], m.id).toBe(m.private ? "private" : "public");
  });

  it("marks `today` on the sections that read the day, and on no others", { timeout: 30_000 }, async () => {
    const sources = import.meta.glob<string>(["./*/*.{ts,tsx}", "!./*/*.test.{ts,tsx}"], {
      query: "?raw",
      import: "default",
      eager: true,
    });
    const modules = import.meta.glob<{ default?: unknown }>("./*/*Section.tsx");
    const sections = await Promise.all(catalog.map(async (m) => ({ m, view: (await m.load()).default })));
    const reading: string[] = [];
    for (const [path, source] of Object.entries(sources)) {
      if (!/\buseTodayData\s*\(/.test(source)) continue;
      const module = await modules[path]?.();
      const found = sections.find((s) => s.view === module?.default);
      expect(found, `${path} calls useTodayData but is no section in the catalog`).toBeDefined();
      reading.push(found!.m.id);
    }
    expect(reading.length).toBeGreaterThan(0);
    expect(reading.sort()).toEqual(catalog.filter((m) => m.today).map((m) => m.id).sort());
  });

  it("loads every section with a hook and three views", { timeout: 30_000 }, async () => {
    await Promise.all(
      catalog.map(async (m) => {
        const module = (await m.load()).default;
        for (const part of ["use", "Mini", "Medium", "Full"] as const) {
          expect(typeof module[part], `${m.id} ${part}`).toBe("function");
        }
      }),
    );
  });
});
