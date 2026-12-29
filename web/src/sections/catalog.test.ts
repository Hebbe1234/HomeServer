import { describe, expect, it } from "vitest";

import { SENSITIVITY } from "../sensitivity";
import { catalog } from "./catalog";
import { BUILTIN_PAGES } from "./pages";

/** The default arrangement: today's site, area by area, top to bottom. */
const DEFAULT: Record<string, string[]> = {
  "front:side": ["clock", "weather", "price", "library", "parcels", "checkin"],
  "front:main": [
    "standing-orders", "search", "brief", "attention", "fresh-start", "guest-chip",
    "timeline", "tomorrow-preview", "page-buttons", "sources", "admin-links", "source-notes",
  ],
  home: ["pocket", "sealed", "commute", "detour", "film-night", "arr-shelf", "stockpile", "shipped", "meals", "home-more"],
  outdoors: ["fresh-air", "light", "bridge-day", "nature", "novelty", "unusual", "fjord", "meter", "sky"],
  me: ["tripwires", "week-margin", "garmin", "welfare", "wish", "birthday", "horizon", "worth-it", "rhythms", "circle"],
  upkeep: ["night-shift", "reentry", "triage", "almanac", "facts", "graveyard", "dark-launches"],
  github: ["dev-counts", "dev-history", "claude-usage", "agent-yield"],
};
const NOT_SHOWN = ["wish-add"];
const ids = catalog.map((m) => m.id);

describe("the section catalog", () => {
  it("has 59 unique ids the hub accepts", () => {
    expect(ids).toHaveLength(59);
    expect(new Set(ids).size).toBe(59);
    for (const id of ids) expect(id).toMatch(/^[a-z0-9][a-z0-9:_-]{0,59}$/);
  });

  it("puts every section in its default place, in today's order", () => {
    for (const [area, expected] of Object.entries(DEFAULT)) {
      expect(catalog.filter((m) => m.area === area).map((m) => m.id), area).toEqual(expected);
    }
    expect(catalog.filter((m) => m.area === null).map((m) => m.id)).toEqual(NOT_SHOWN);
    expect(ids).toEqual([
      ...DEFAULT["front:side"]!, ...DEFAULT["front:main"]!, ...NOT_SHOWN,
      ...DEFAULT.home!, ...DEFAULT.outdoors!, ...DEFAULT.me!, ...DEFAULT.upkeep!, ...DEFAULT.github!,
    ]);
  });

  it("has no default place outside the front page and the movable pages", () => {
    const areas = new Set(["front:side", "front:main", ...BUILTIN_PAGES.filter((p) => p.movable).map((p) => p.id)]);
    for (const m of catalog) if (m.area !== null) expect(areas, m.id).toContain(m.area);
  });

  it("agrees with the guest mode list on what is private", () => {
    for (const m of catalog) {
      const listed = SENSITIVITY[m.id];
      if (listed) expect(m.private, m.id).toBe(listed === "private");
    }
  });

  it("has every private section on the guest mode list, so the list is complete", () => {
    for (const m of catalog.filter((s) => s.private)) expect(SENSITIVITY[m.id], m.id).toBe("private");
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
